import base64
from collections import Counter, defaultdict
from io import BytesIO
from itertools import islice
import os
import re
from flask import Blueprint, jsonify, render_template, request, flash, redirect,url_for, session,  current_app, abort
from flask_login import login_required, current_user # current user function is if the user is logged in, it will give all the info about the user(name,notes,email etc)
from matplotlib import pyplot as plt
import numpy as np
import pandas as pd
import plotly
from sqlalchemy import and_,or_
from .models import FrequenItemsets, User, userDetails,JobDetail,AssociationRulesProgLang,AssociationRules
from . import db
import json
from sqlalchemy.sql import func
from mlxtend.preprocessing import TransactionEncoder
from mlxtend.frequent_patterns import fpgrowth, association_rules
import folium
from folium.features import GeoJsonTooltip
from wordcloud import WordCloud
from nltk.corpus import stopwords
import nltk
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import plotly.express as px
import plotly.io as pio
import seaborn as sns
import plotly.graph_objs as go
import networkx as nx
import plotly

# define blueprint of the application
views = Blueprint('views', __name__)

SYSTEM_INSTRUCTION = "You are an expert in IT careers, with extensive knowledge of trending skill sets, job requirements, and FP-Growth. Your task is to engage in conversations about trending IT skills and provide clear, concise explanations of these skills and inquiries about emerging technologies and tools. Explain technical concepts in a way that is easy for fresh graduates and job seekers to understand, while maintaining technical accuracy, using relevant examples. Make the conversation both informative and engaging. Provide insights into the importance of these skills in the current job market and offer advice on how to develop them"

_chat_model = None

def get_chat_model():
    """Build the Gemini model lazily; returns None if the package or API key is missing."""
    global _chat_model
    if _chat_model is not None:
        return _chat_model
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    try:
        import google.generativeai as genai
    except ImportError:
        return None
    genai.configure(api_key=api_key)
    _chat_model = genai.GenerativeModel(
        model_name="gemini-1.5-pro",
        safety_settings=[
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
        ],
        generation_config={
            "temperature": 0,
            "top_p": 0.95,
            "top_k": 64,
            "max_output_tokens": 8192,
            "response_mime_type": "text/plain",
        },
        system_instruction=SYSTEM_INSTRUCTION,
    )
    return _chat_model

history = []

_stopwords_cache = None

def get_english_stopwords():
    """Return NLTK English stopwords, downloading the corpus on first use if needed."""
    global _stopwords_cache
    if _stopwords_cache is None:
        try:
            _stopwords_cache = set(stopwords.words('english'))
        except LookupError:
            nltk.download('stopwords', quiet=True)
            _stopwords_cache = set(stopwords.words('english'))
    return _stopwords_cache

@views.route('/chat', methods=['POST'])
def chat():
    user_input = (request.get_json(silent=True) or {}).get('message')
    if not user_input:
        return jsonify({'error': 'No message provided'}), 400

    model = get_chat_model()
    if model is None:
        return jsonify({'error': 'chat disabled: Gemini is not configured'}), 503

    chat_session = model.start_chat(history=history)
    response = chat_session.send_message(user_input)
    model_response = response.text

    history.append({"role": "user", "parts": [user_input]})
    history.append({"role": "model", "parts": [model_response]})

    return jsonify({'response': model_response})

@views.route('/try')
def try_page():
    return render_template('try.html', user=current_user)

@views.route('/leftSidebar')
@login_required
def leftSidebar():
    return render_template('left-sidebar.html', user=current_user)

@views.route('/element')
def element():
  return render_template('element.html', user=current_user)

# def jobsFunc(jobs, total_cnt):
#      # Initialize the dictionary to store the frequency of each keyword
#     keyword_freq = defaultdict(int)

#     # Iterate through each job
#     for job in jobs:
#         total_cnt += job.noOfJobs  # Sum the number of jobs for each job listing
#         # Split the keywords by comma
#         keywords = job.keyword.split(', ')
#         # Iterate through each keyword
#         for keyword in keywords:
#             # Strip any leading/trailing spaces and convert to lowercase
#             cleaned_keyword = keyword.strip().lower()
#             # Update the frequency count for the keyword
#             keyword_freq[cleaned_keyword] += job.noOfJobs

#     # Sort the dictionary by values in descending order
#     sorted_keyword_counts = dict(sorted(keyword_freq.items(), key=lambda item: item[1], reverse=True))
    
#     return sorted_keyword_counts, total_cnt

def tableJobsFunc(dfDashBoardDetail=None):
    ### dfDashBoardDetail is consist with all of the data in Job Details + filtered_keywords

    if dfDashBoardDetail is None:
        # Fetch the data if not provided
        dfDashBoardDetail, _ = filter_data()

    for entry in dfDashBoardDetail:
        if 'filtered_keywords' not in entry:
            raise KeyError("Key 'filtered_keywords' does not exist in some dictionaries of dfDashBoardDetail.")
        
    # Filter the list of dictionaries based on the 'filtered_keywords' key
    filtered_data = [entry for entry in dfDashBoardDetail if entry['filtered_keywords']]

    # Initialize a Counter to count the occurrences of each keyword combination
    combination_counter = Counter()

    # Iterate over the filtered data
    for entry in filtered_data:
        # Get the combination of keywords as a sorted, comma-separated string
        keywords = ', '.join(sorted(entry['filtered_keywords'].split(', ')))
        combination_counter[keywords] += 1

    # Sort the keyword combinations by count in descending order
    sorted_combination_counts = sorted(combination_counter.items(), key=lambda x: x[1], reverse=True)

    return sorted_combination_counts

# DASHBOARD
@views.route('/')
@login_required
def home():
    ### dfDashBoardDetail is consist with all of the data in Job Details + filtered_keywords
    dfDashBoardDetail, data_df_Pie = filter_data()

    ### this is for INDIVIDUAL KEYWORD
    total_cnt, sorted_keyword_counts=keyword_counts(data_df_Pie)

     # Slice the sorted keyword counts to the top 10
    sorted_keyword_counts = sorted_keyword_counts.head(10)
    
    # Prepare data for charting
    labels = list(sorted_keyword_counts['Keyword'])
    countData = list(sorted_keyword_counts['Count'])
    percentageData = [round((count / total_cnt) * 100, 2) for count in countData]  # Calculate percentage
    
    # data for trending skill (group)
    data_groupedSkill = tableJobsFunc(dfDashBoardDetail)


    # Take the top 10 trending skill (group)
    data_groupedSkill = data_groupedSkill[:10]
    
    main_category_freq = defaultdict(int)
    subcategory_freq = defaultdict(lambda: defaultdict(int))
    # After calculating main_category_freq
    main_categories = {
        'JavaScript': ['javascript'],
        'HTML': ['html'],
        'Python': ['python'],
        'SQL': ['sql'],
        'Java': ['java'],
        'C#': ['c#'],
    }

    for index, row in data_df_Pie.iterrows():
        keywords = row['filtered_keywords'].split(', ')
        for keyword in keywords:
            keyword = keyword.strip().lower()
            for main_category, subcategories in main_categories.items():
                if keyword in subcategories:
                    main_category_freq[main_category] += 1
                    break
            for subcategory in keywords:
                subcategory = subcategory.strip().lower()
                if keyword != subcategory:
                    subcategory_freq[keyword][subcategory] += 1

    main_category_total_freq = defaultdict(int)
    for main_category, subcategory_dict in subcategory_freq.items():
        for subcategory, sub_freq in subcategory_dict.items():
            main_category_total_freq[main_category] += sub_freq

    for main_category in main_category_freq:
        main_category_total_freq[main_category] += main_category_freq[main_category]

    sorted_main_categories = sorted(main_category_freq.items(), key=lambda x: x[1], reverse=True)

    map1 = 'map.html'
    map2 = 'Cmap.html'

    ### WORDCLOUD 
    data = JobDetail.query.all()

    # Concatenate all entries in the Job_Details column into a single string
    comments = " ".join([d.job_details for d in data if d.job_details])

    # Converting the whole text to lowercase
    comments_cleaned = comments.lower()

    # Deleting everything which is not characters and numbers
    comments_cleaned = re.sub(r'[^a-zA-Z0-9 ]', ' ', comments_cleaned)

    # Stripping extra spaces in the text
    comments_cleaned = re.sub(r' +', ' ', comments_cleaned)

    nltk_stopwords = get_english_stopwords()

    # Create a word cloud instance with the specified parameters
    wordcloud = WordCloud(
        max_words=100,
        max_font_size=500,
        font_step=2,
        stopwords=nltk_stopwords,
        background_color='white',
        width=1000,
        height=720
    ).generate(comments_cleaned)

    # Save the word cloud image
    wc_filename = 'wordcloud.png'
    wc_path = os.path.join(current_app.static_folder, wc_filename)
    wordcloud.to_file(wc_path)

    # Average low and high salary
    # Define the filtering conditions
    filter_conditions = (
        JobDetail.low_salary > 0,
        JobDetail.high_salary > 0
    )

    # Calculating the average low and high salary
    average_low_salary = db.session.query(
        func.avg(JobDetail.low_salary)
    ).filter(*filter_conditions).scalar()

    average_high_salary = db.session.query(
        func.avg(JobDetail.high_salary)
    ).filter(*filter_conditions).scalar()

    # Format the average salaries to 2 decimal places
    formatted_average_low_salary = "{:.2f}".format(average_low_salary)
    formatted_average_high_salary = "{:.2f}".format(average_high_salary)

    # Retrieve all low and high salaries that meet the conditions
    low_salaries = db.session.query(JobDetail.low_salary).filter(*filter_conditions).all()
    high_salaries = db.session.query(JobDetail.high_salary).filter(*filter_conditions).all()

    # Extract salary values from the query results
    low_salaries = [salary[0] for salary in low_salaries]
    high_salaries = [salary[0] for salary in high_salaries]

    # Combine the lists of salaries
    all_salaries = low_salaries + high_salaries

    # Sort the combined list
    all_salaries.sort()

    # Calculate the median
    n = len(all_salaries)
    if n % 2 == 1:
        median_salary = all_salaries[n // 2]
    else:
        median_salary = (all_salaries[n // 2 - 1] + all_salaries[n // 2]) / 2

    formattedMedianSalary = "{:.2f}".format(median_salary)

    dataAR = dashAssociationRules()
    # Sort the keyword combinations alphabetically by the keywords
    sorted_alphabetically = sorted(dataAR, key=lambda x: x.consequents)[:5]

    # with db.session.no_autoflush:
    #     # Query to get the job details
    #     query = db.session.query(
    #         JobDetail.subclass_description,
    #     ).all()

    #     # Convert query result to a dataframe
    #     data_subclass = pd.DataFrame([{
    #         'subclass_description': q.subclass_description,
    #     } for q in query])

    # Prepare the data for the treemap
    datadf = jobDetailsQueryToDF()
    subclass_counts = datadf['subclass_description'].value_counts().reset_index()
    subclass_counts.columns = ['subclass_description', 'Count']

    # Create the treemap with custom hover template
    fig = px.treemap(
        subclass_counts, 
        path=['subclass_description'], 
        values='Count', 
        hover_name='subclass_description',
        hover_data={'Count': True},
    )

    fig.update_traces(
        hovertemplate='<b>%{label}</b><br>No of Jobs: %{value}<extra></extra>',
        textinfo="label+value",
        textfont=dict(color='black')
    )

    fig.update_layout(
        plot_bgcolor='rgba(0,0,0,0)',
        paper_bgcolor='rgba(0,0,0,0)',
        font=dict(color='white'),
        title_font=dict(size=20, color='white', family="Arial")
    )

    # Convert the plotly figure to HTML
    fig_html = pio.to_html(fig, full_html=False)

    graph_data = create_network_graph()

    return render_template('home.html', user=current_user,
                           dataAR = sorted_alphabetically, 
                           total_cnt=total_cnt, 
                           data_groupedSkill=data_groupedSkill, 
                           labels=labels, 
                           percentageData=percentageData, 
                           countData=countData, 
                           main_categories=sorted_main_categories, 
                           subcategory_freq=subcategory_freq, 
                           lowSalary=formatted_average_low_salary, 
                           highSalary=formatted_average_high_salary, 
                           medianSalary=formattedMedianSalary, 
                           map1=map1, 
                           map2=map2, 
                           plot=fig_html, 
                           graph_data=graph_data, 
                           wordcloud_path=wc_filename) 

def dashAssociationRules():
    dataAR = AssociationRules.query.all()

    # Process data
    dataAR = process_data(dataAR)

    # Sort data by confidence
    dataAR_sorted_by_confidence = sorted(dataAR, key=lambda x: x.confidence, reverse=True)

    return dataAR_sorted_by_confidence


def process_data(data):
    for row in data:
        # print(f"Processing row: {row}")  # Debugging print
        row.antecedents = row.antecedents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        row.antecedents = ', '.join(row.antecedents)
        row.consequents = row.consequents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        row.consequents = ', '.join(row.consequents)
    return data

def frequentItemsets():
    data = FrequenItemsets.query.all()
    processed_data = []
    for row in data:
        itemsets = row.itemsets.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        processed_data.append({'id': row.id, 'support': row.support, 'itemsets': ', '.join(itemsets)})
    return pd.DataFrame(processed_data)
    

@views.route('/setSkills')
@login_required
def setSkills():
    table_dict = tableJobsFunc()
    return render_template('setSkills.html', user=current_user, table_dict=table_dict)

@views.route('/details', methods=['GET','POST'])
@login_required
def details():
  datadf = jobDetailsQueryToDF()
  dataSubclass = datadf.groupby('subclass_description').size().reset_index()['subclass_description'].tolist()
  dataRole = datadf.groupby('role').size().reset_index()['role'].tolist()
  _, keyword_counts_all_df = keyword_counts_all()
  keywords = keyword_counts_all_df['Keyword'].tolist()


  if request.method == 'POST':
    fieldOfStudy = request.form.get('fieldOfStudy')
    qualification = request.form.get('quali')  # Retrieve custom location if 'other' is selected
    if not qualification or qualification.lower() == 'null':
      qualification = request.form.get('other-quali')
    location = request.form.get('location')
    yearsOfExp = request.form.get('yearsOfExp')
    employmentType = request.form.get('employmentType')
    skills = request.form.getlist('skills')  # Retrieve list of selected skills (ni multiple option)
    subclass_desc = request.form.getlist('dataSubclass')
    role = request.form.getlist('dataRole')

    # Check if skills list contains only empty values
    if all(skill == "" for skill in skills):
        skills_merged = ""
    else:
        skills_merged = ', '.join(skill for skill in skills if skill != "")

    # Check if subclass_desc list contains only empty values
    if all(s == "" for s in subclass_desc):
        category_merged = ""
    else:
        category_merged = ', '.join(s for s in subclass_desc if s != "")

    # Check if role list contains only empty values
    if all(r == "" for r in role):
        role_merged = ""
    else:
        role_merged = ', '.join(r for r in role if r != "")


    # add to db
    new_details = userDetails(skills=skills_merged, fieldOfStudy=fieldOfStudy, location=location, role=role_merged, category=category_merged, employmentType=employmentType, qualification=qualification, yearsOfExp=yearsOfExp, user_id=current_user.id)
    db.session.add(new_details)
    db.session.commit()
    flash('Details Added!', category='success')
  return render_template('details.html', user=current_user, dataSubclass=dataSubclass, dataRole=dataRole, keywords=keywords) 

@views.route('/show_details', methods=['GET','POST'])
@login_required  # Ensure this route is protected
def show_details():
    # # Fetch only the details of the logged-in user
    details = userDetails.query.filter_by(user_id=current_user.id).all()
    
    user_preferences = [{
        'skills': new_details.skills.lower() if new_details.skills else '',
        'location': new_details.location.lower() if new_details.location else '',
        'employment_type': new_details.employmentType.lower() if new_details.employmentType else '',
        'role': new_details.role.lower() if new_details.role else '',
        'subclass_description': new_details.category.lower() if new_details.category else ''
    } for new_details in details]
    
    return(jsonify(user_preferences))

@views.route('/chart')
def chart():
    total_cnt, sorted_keyword_counts=keyword_counts()

    # Prepare data for charting
    labels = list(sorted_keyword_counts['Keyword'])
    countData = list(sorted_keyword_counts['Count'])
    percentageData = [round((count / total_cnt) * 100, 2) for count in countData]  # Calculate percentage
    return render_template('chart.html', user=current_user, 
                           sorted_keyword_counts=sorted_keyword_counts, labels=labels,countData=countData,
                           percentageData=percentageData,total_cnt=total_cnt) 

@views.route('/keywordVisualize')
def kVisualize():
    all_keyword = dropdownAllKeyword()
    _ , keyword_counts_all_df = keyword_counts_all()

    return render_template('/keyword.html', user=current_user, data=keyword_counts_all_df, all_keyword=all_keyword)


@views.route('/keyword_details/<keyword>')
@login_required
def keyword_details(keyword):
    dataKeyword,keywords_count= get_keyword_details(keyword)
    details = process_keyword(dataKeyword,keywords_count)
    
    # print(f"Processed Details: {details}")  # Debugging print

    if not details:   # SQLAlchemy's query.all() method returns a list, not a DataFrame. So use 'not' operator instead of attribute 'empty
        # Optionally use flash to send a message to the next request
        flash('No details found for the keyword: {}'.format(keyword), 'error')
        # Redirect to an error page or render it directly with a message
        return render_template('error.html', user=current_user, message='No association rules found for the specified keyword.')
    return render_template("keyword_details.html", user=current_user, details=details, keyword=keyword)

def get_keyword_details(keyword):
    exact_match = f"frozenset({{'{keyword}'}})"
    
    # Query the database
    filtered_data = db.session.query(AssociationRules).filter_by(antecedents=exact_match).all()

    _ , keyword_counts_all_df = keyword_counts_all()

    # Convert the keyword counts dataframe to a dictionary
    keywords_count = keyword_counts_all_df.set_index('Keyword')['Count'].to_dict()

    # print(f"Filtered Data: {filtered_data}")  # Debugging print

    return filtered_data, keywords_count
 
def process_keyword(dataKeyword, keywords_count):
        processed_data = []
        for row in dataKeyword:
            # print(f"Processing row: {row}")  # Debugging print
            formatted_antecedents = format_keywords(row.antecedents, keywords_count)
            formatted_consequents = format_keywords(row.consequents, keywords_count)
            
            formatted_row = {
                'formatted_antecedents': formatted_antecedents,
                'formatted_consequents': formatted_consequents,
                'confidence': f"{float(row.confidence) * 100:.2f}%",
                'support': f"{float(row.support) * 100:.2f}%"
            }
            processed_data.append(formatted_row)
        return sorted(processed_data, key=lambda x: float(x['confidence'].replace('%', '')), reverse=True)[:10]

def format_keywords(keywords, keywords_count):
    # Extract individual keywords, and map them to their counts
    keys = keywords.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
    return [{'keyword': key.strip(), 'freq': keywords_count.get(key.strip(), 0)} for key in keys]

def load_geojson():
    """Load the Malaysia GeoJSON (path from GEOJSON_PATH); returns None if the file is absent."""
    path = current_app.config['GEOJSON_PATH']
    if not os.path.isfile(path):
        return None
    import geopandas as gpd
    return gpd.read_file(path)

@views.route('/Cmaps')
@login_required
def Cmaps():
    gdf = load_geojson()
    if gdf is None:
        return render_template('map_missing.html', user=current_user)

    # Query the JobDetail table
    states_count = db.session.query(JobDetail.states, func.count(JobDetail.id).label('count')) \
                          .group_by(JobDetail.states).all()

    # Convert query result to DataFrame
    states_count_df = pd.DataFrame(states_count, columns=['state', 'count'])

    # Full state_mapping dictionary
    state_mapping = {
        'kuala lumpur': 'Federal Territory of Kuala Lumpur',
        'putrajaya': 'Federal Territory of Putrajaya',
        'penang': 'Penang',
        'johor': 'Johor',
        'kedah': 'Kedah',
        'kelantan': 'Kelantan',
        'melaka': 'Melaka',
        'negeri sembilan': 'Negeri Sembilan',
        'pahang': 'Pahang',
        'perak': 'Perak',
        'perlis': 'Perlis',
        'sabah': 'Sabah',
        'sarawak': 'Sarawak',
        'selangor': 'Selangor',
        'terengganu': 'Terengganu',
        'labuan': 'Federal Territory of Labuan'
    }

    # Map the state names
    states_count_df['state'] = states_count_df['state'].replace(state_mapping)

    # Merge the data
    merged_gdf = gdf.merge(states_count_df, left_on='name', right_on='state', how='left')

    # Initialize a folium map centered around Malaysia
    m = folium.Map(location=[4.2105, 101.9758], zoom_start=6, tiles=None)  # No base tiles

    # Define custom threshold scale
    # bins must increase monotonically, so the max is merged in rather than always appended last
    threshold_scale = sorted({1, 100, 500, 1500, int(states_count_df['count'].max())})

    # Add the GeoDataFrame to the map using a choropleth layer
    folium.Choropleth(
        geo_data=merged_gdf,
        name='choropleth',
        data=merged_gdf,
        columns=['name', 'count'],
        key_on='feature.properties.name',
        fill_color='YlGnBu',
        fill_opacity=0.7,
        line_opacity=0.2,
        threshold_scale=threshold_scale,
        legend_name='Job Count'
    ).add_to(m)

    # Add the GeoJson layer for tooltips and highlighting
    folium.GeoJson(
        merged_gdf,
        name='State Borders',
        style_function=lambda feature: {
            'color': 'black',
            'weight': 1,
            'fillOpacity': 0
        },
    ).add_to(m)

    # Save the map as an HTML file
    map_filename = 'Cmap.html'
    map_path = os.path.join(current_app.static_folder, map_filename)
    m.save(map_path)

    return render_template('Cmaps.html', user=current_user, map_filename=map_filename)

@views.route('/maps')
@login_required
def maps():
    gdf = load_geojson()
    if gdf is None:
        return render_template('map_missing.html', user=current_user)

    # Query the JobDetail table
    states_count = db.session.query(JobDetail.states, func.count(JobDetail.id).label('count')) \
                          .group_by(JobDetail.states).all()

    # Convert query result to DataFrame
    states_count_df = pd.DataFrame(states_count, columns=['state', 'count'])


    # Full state list for mapping dictionary
    state_mapping = {
        'kuala lumpur': 'Federal Territory of Kuala Lumpur',
        'putrajaya': 'Federal Territory of Putrajaya',
        'penang': 'Penang',
        'johor': 'Johor',
        'kedah': 'Kedah',
        'kelantan': 'Kelantan',
        'melaka': 'Melaka',
        'negeri sembilan': 'Negeri Sembilan',
        'pahang': 'Pahang',
        'perak': 'Perak',
        'perlis': 'Perlis',
        'sabah': 'Sabah',
        'sarawak': 'Sarawak',
        'selangor': 'Selangor',
        'terengganu': 'Terengganu',
        'labuan': 'Federal Territory of Labuan'
    }

    # Map the state names
    states_count_df['state'] = states_count_df['state'].replace(state_mapping)

    # Merge the data
    merged_gdf = gdf.merge(states_count_df, left_on='name', right_on='state', how='left')

    # Initialize a folium map centered around Malaysia
    m = folium.Map(location=[4.2105, 101.9758], zoom_start=6, tiles=None)  # No base tiles

    # Add the GeoDataFrame to the map
    for _, row in merged_gdf.iterrows():
        count = int(row['count']) if pd.notna(row['count']) else 0
        feature = {
            'type': 'Feature',
            'geometry': row['geometry'].__geo_interface__,
            'properties': {'name': row['name'], 'count': count}
        }

        # Create a popup content
        popup_content = f"<b>State:</b> {row['name']}<br><b>No Of Jobs:</b> {count}"
        popup = folium.Popup(popup_content, max_width=300)

        # Add Popup to GeoJson
        geojson = folium.GeoJson(
            feature,
            style_function=lambda feature: {
                'fillColor': 'blue' if feature['properties']['count'] > 0 else None,
                'color': 'black',
                'weight': 1,
                'fillOpacity': 0.6,
            }
        ).add_to(m)
        geojson.add_child(popup)

        # Add CircleMarker if there is a count
        if count > 0:
            centroid = row['geometry'].centroid
            marker_size = count / 60  # Adjust the divisor to scale marker size appropriately
            marker = folium.CircleMarker(
                location=[centroid.y, centroid.x],
                radius=marker_size,
                color='red',  # Use a different color for the marker
                fill=True,
                fill_color='red',
                fill_opacity=0.6,
                popup=popup_content
            ).add_to(m)

    # Save the map as an HTML file
    map_filename = 'map.html'
    map_path = os.path.join(current_app.static_folder, map_filename)
    m.save(map_path)

    return render_template('maps.html', user=current_user, map_filename=map_filename)

def sortingFuncAKPL():
    sort_by = request.args.get('sort_by', 'support')
    sort_order = request.args.get('sort_order', 'asc')

    if sort_by not in ['support', 'confidence']:
        sort_by = 'support'

    if sort_order not in ['asc', 'desc']:
        sort_order = 'asc'

    data = AssociationRulesProgLang.query.order_by(
        getattr(getattr(AssociationRulesProgLang, sort_by), sort_order)()
    ).all()

    for row in data:
        row.antecedents = row.antecedents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        row.antecedents = ', '.join(row.antecedents)
        row.consequents = row.consequents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        row.consequents = ', '.join(row.consequents)
        row.confidence = f"{float(row.confidence) * 100:.2f}%"
        row.support = f"{float(row.support) * 100:.2f}%"
    
    return sort_by,sort_order,data

# @views.route('/associateKeywordProgLang')
# @login_required
# def associateKeywordProgLang():
#     sort_by, sort_order,data = sortingFuncAKPL()

#     return render_template('associateKeywordProgLang.html', user=current_user, data=data, sort_by=sort_by, sort_order=sort_order)

@views.route('/associateKeyword')
@login_required
def associateKeyword():
    sort_by, sort_order,data = sortingFuncAK()
    all_keyword=dropdownAllKeyword()

    return render_template('associateKeyword.html', user=current_user, data=data, sort_by=sort_by, sort_order=sort_order, all_keyword=all_keyword)

def sortingFuncAK():
    sort_by = request.args.get('sort_by', 'support')
    sort_order = request.args.get('sort_order', 'asc')

    if sort_by not in ['support', 'confidence']:
        sort_by = 'support'

    if sort_order not in ['asc', 'desc']:
        sort_order = 'asc'

    with db.session.no_autoflush:
        data = AssociationRules.query.order_by(
            getattr(getattr(AssociationRules, sort_by), sort_order)()
        ).all()

    for row in data:
        row.antecedents = row.antecedents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        row.antecedents = ', '.join(row.antecedents)
        row.consequents = row.consequents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        row.consequents = ', '.join(row.consequents)
        row.confidence = f"{float(row.confidence) * 100:.2f}%"
        row.support = f"{float(row.support) * 100:.2f}%"

    return sort_by,sort_order,data

def sort_and_combine(*args):
    combined_list = []
    for arg in args:
        combined_list.extend(arg.split(', '))
    return ', '.join(sorted(combined_list))

def filter_and_recommend(user_preferences):
    query = db.session.query(
        JobDetail.id,
        JobDetail.job_title,
        JobDetail.company_name,
        JobDetail.company_rating,
        JobDetail.teaser,
        JobDetail.role,
        JobDetail.location,
        JobDetail.bullet_points,
        JobDetail.subclass_description,
        JobDetail.employment_type,
        JobDetail.low_salary,
        JobDetail.high_salary,
        JobDetail.ave_salary,
        JobDetail.extra_salarydesc,
        JobDetail.formatted_date,
        JobDetail.states,
        JobDetail.job_details,
        JobDetail.registration_no,
        JobDetail.advertisers_description,
        JobDetail.formatted_date,
        JobDetail.country_code,
        JobDetail.date,
        JobDetail.time,
        JobDetail.keyword
    ).distinct()

    print("Initial job count:", query.count())

    filters = []

    if user_preferences['location']:
        filters.append(JobDetail.states.ilike(f"%{user_preferences['location']}%"))

    if user_preferences['Employment_Type']:
        filters.append(JobDetail.employment_type.ilike(user_preferences['Employment_Type']))

    if user_preferences['role']:
        roles = [role.strip() for role in user_preferences['role'].split(', ')]
        role_filters = [JobDetail.role.ilike(f"%{role}%") for role in roles]
        filters.append(or_(*role_filters))
    else:
        roles = []

    if filters:
        query = query.filter(and_(*filters))

    print("Filtered job count:", query.count())

    result = query.all()

    filtered_data = pd.DataFrame(result, columns=[
        'id', 'job_title', 'company_name', 'company_rating', 'teaser', 'role', 'location', 'bullet_points',
        'subclass_description', 'employment_type', 'low_salary', 'high_salary', 'ave_salary', 'extra_salarydesc',
        'formatted_date', 'states', 'job_details', 'registration_no', 'advertisers_description', 'formatted_date',
        'country_code', 'date', 'time', 'keyword'
    ])

    if filtered_data.empty:
        return pd.DataFrame()

    filtered_data = filtered_data.drop_duplicates(subset=[
        'company_name', 'keyword', 'teaser', 'states', 'job_title'
    ])

    print(f"Number of duplicates after dropping: {filtered_data.duplicated(subset=['company_name', 'keyword', 'teaser', 'states', 'job_title']).sum()}")

    filtered_data['keyword'] = filtered_data['keyword'].fillna('')
    filtered_data['role'] = filtered_data['role'].fillna('')
    filtered_data['subclass_description'] = filtered_data['subclass_description'].fillna('')
    filtered_data['states'] = filtered_data['states'].fillna('')

    combined_text_features = filtered_data['keyword'] + ' ' + filtered_data['subclass_description'] + ' ' + filtered_data['role'] + ' ' + filtered_data['states']

    vectorizer = TfidfVectorizer(stop_words='english', max_features=1000, ngram_range=(1, 3))
    tfidf_features = vectorizer.fit_transform(combined_text_features)

    user_preferences['skills'] = sort_and_combine(user_preferences['skills'])
    user_preferences['role'] = sort_and_combine(user_preferences['role'])
    user_preferences['subclass_description'] = sort_and_combine(user_preferences['subclass_description'])

    user_combined_skills = user_preferences['skills'] + ' ' + user_preferences['subclass_description'] + ' ' + user_preferences['role'] + ' ' + user_preferences['location']
    user_skills_vector = vectorizer.transform([user_combined_skills])

    cosine_similarities = cosine_similarity(user_skills_vector, tfidf_features).flatten()

    filtered_data['similarity_score'] = cosine_similarities
    filtered_data['match_score'] = filtered_data['similarity_score']

    weights = {'location': 2, 'Employment_Type': 1, 'role': 1.5}
    if 'location' in user_preferences:
        filtered_data['match_score'] += (filtered_data['states'].str.lower() == user_preferences['location'].lower()).astype(int) * weights['location']
    if 'Employment_Type' in user_preferences:
        filtered_data['match_score'] += (filtered_data['employment_type'].str.lower() == user_preferences['Employment_Type'].lower()).astype(int) * weights['Employment_Type']
    if 'role' in user_preferences:
        filtered_data['match_score'] += filtered_data['role'].str.lower().apply(lambda x: any(role in x for role in roles)).astype(int) * weights['role']

    filtered_data = filtered_data[filtered_data['match_score'] > 0].sort_values(by='match_score', ascending=False)

    filtered_data['similarity_score'] = (filtered_data['similarity_score'] * 100).round(2)
    filtered_data['match_score'] = filtered_data['match_score'].astype(float).round(2)

    top_5_results = filtered_data.head(5)

    return top_5_results if not top_5_results.empty else pd.DataFrame()

@views.route('/recommendation_page')
@login_required
def recommendation_page():
    # Fetch the user's details from the database
    user_details = userDetails.query.filter_by(user_id=current_user.id).first()

    if not user_details:
        flash('No user details found. Please add your details first.', 'error')
        return redirect(url_for('views.details'))  # Redirect to details page if no details found
    
    # Create a dictionary of user preferences from the retrieved details
    user_preferences = {
        'skills': user_details.skills.lower() if user_details.skills else '',
        'location': user_details.location.lower() if user_details.location else '',
        'Employment_Type': user_details.employmentType.lower() if user_details.employmentType else '',
        'role': user_details.role.lower() if user_details.role else '',
        'subclass_description': user_details.category.lower() if user_details.category else ''
    }

    # Get recommended jobs based on user preferences
    recommended_jobs = filter_and_recommend(user_preferences)

    if recommended_jobs.empty:
        flash('No jobs found after handling data types.', 'error')
        return render_template('error.html', user=current_user, message='No jobs found after handling data types.')
    
    results = recommended_jobs[[ 'id', 'job_title', 'company_name', 'company_rating', 'teaser', 'role', 'location', 'bullet_points',
        'subclass_description', 'employment_type', 'low_salary', 'high_salary', 'ave_salary', 'extra_salarydesc',
        'formatted_date', 'states', 'job_details', 'registration_no', 'advertisers_description', 'formatted_date',
        'country_code', 'date', 'time', 'keyword', 'similarity_score', 'match_score']].to_dict(orient='records')
    
    user_details = userDetails.query.filter_by(user_id=current_user.id).first()
    skill = (user_details.skills or '').lower()
    print(f'This is user skill: {skill}')
    skillRecommendations = get_skill_recommendation(skill)

    print(f'This is the recommendation skill: {skillRecommendations}')
    
    return render_template("recommendation_page.html", user=current_user, results=results, skillRecommendations=skillRecommendations)

@views.route('/jobDetails/<int:id>')
@login_required
def jobDetails(id):
    # Query to get the job detail by id
    query = db.session.query(
        JobDetail.id,
        JobDetail.job_title,
        JobDetail.company_name,
        JobDetail.company_rating,
        JobDetail.teaser,
        JobDetail.role,
        JobDetail.location,
        JobDetail.bullet_points,
        JobDetail.subclass_description,
        JobDetail.employment_type,
        JobDetail.low_salary,
        JobDetail.high_salary,
        JobDetail.ave_salary,
        JobDetail.extra_salarydesc,
        JobDetail.formatted_date,
        JobDetail.states,
        JobDetail.job_details,
        JobDetail.registration_no,
        JobDetail.advertisers_description,
        JobDetail.formatted_date,
        JobDetail.country_code,
        JobDetail.date,
        JobDetail.time,
        JobDetail.keyword
    ).filter(JobDetail.id == id).first()

    if query is None:
        abort(404)

    # Convert result to a dictionary to pass to the template
    job_details = {
        'id': query.id,
        'job_title': query.job_title,
        'company_name': query.company_name,
        'company_rating': query.company_rating,
        'teaser': query.teaser,
        'role': query.role,
        'location': query.location,
        'bullet_points': query.bullet_points,
        'subclass_description': query.subclass_description,
        'employment_type': query.employment_type,
        'low_salary': query.low_salary,
        'high_salary': query.high_salary,
        'ave_salary': query.ave_salary,
        'extra_salarydesc': query.extra_salarydesc,
        'formatted_date': query.formatted_date,
        'states': query.states,
        'job_details': query.job_details,
        'registration_no': query.registration_no,
        'advertisers_description': query.advertisers_description,
        'country_code': query.country_code,
        'date': query.date,
        'time': query.time,
        'keyword': query.keyword
    }

    user_details = userDetails.query.filter_by(user_id=current_user.id).first()
    skill = (user_details.skills or '').lower() if user_details else ''
    skillRecommendations = get_skill_recommendation(skill) if skill else []
    
    # Render the template and pass the job details
    return render_template('jobDetails.html', user=current_user, job=job_details, skillRecommendations=skillRecommendations)

def dropdownAllKeyword():
    _ , keyword_counts_all_df = keyword_counts_all()
    keywords = keyword_counts_all_df['Keyword'].tolist()
    query = request.args.get('query', '').lower()
    keywords_all = [keyword for keyword in keywords if query in keyword.lower()]
    return keywords_all


@views.route('/dropdown', methods=['GET'])
@login_required
def dropdown():
    # Extract keywords from the keyword_counts function
    _ , keyword_counts_df = keyword_counts()
    keywords = keyword_counts_df['Keyword'].tolist()
    query = request.args.get('query', '').lower()
    filtered_keywords = [keyword for keyword in keywords if query in keyword.lower()]
    return jsonify(filtered_keywords)

@views.route('/search', methods=['GET'])
@login_required
def trial():
    # data for trending skill (group)
    data_groupedSkill = tableJobsFunc()
    query = request.args.get('query', '').lower()
    filtered_keywords = [item for item in data_groupedSkill if query in item[0].lower()]
    return jsonify(filtered_keywords[:10])

@views.route('/tryForm', methods=['POST'])
@login_required
def trylu():
    selected_options = request.form.getlist('dataSubclass')
    return f"Selected options (no Actions): {', '.join(selected_options)}"

# filtered_keywords here is only the keywords (individual & prog language) and the count
# @views.route('/keyword_counts')
def  keyword_counts(data=None):
    if data is None:
        # Fetch the data if not provided
        _ , data = filter_data()

    # Extract all keywords into a single list
    all_keywords = data['filtered_keywords'].dropna().apply(lambda x: x.split(', ')).sum()

    keyword_counts = Counter(all_keywords)

    # Calculate the total count of all filtered keywords
    total_count = sum(keyword_counts.values())

    # Convert the counts to a dataframe for better display
    keyword_counts_df = pd.DataFrame(keyword_counts.items(), columns=['Keyword', 'Count']).sort_values(by='Count', ascending=False)

    return total_count,keyword_counts_df

# job details + filtered_keyword(programming languages), keyword for every job (programming language)
def filter_data():
    query = db.session.query(
        JobDetail.id,
        JobDetail.job_title,
        JobDetail.company_name,
        JobDetail.company_rating,
        JobDetail.teaser,
        JobDetail.role,
        JobDetail.location,
        JobDetail.bullet_points,
        JobDetail.subclass_description,
        JobDetail.employment_type,
        JobDetail.low_salary,
        JobDetail.high_salary,
        JobDetail.ave_salary,
        JobDetail.extra_salarydesc,
        JobDetail.formatted_date,
        JobDetail.states,
        JobDetail.job_details,
        JobDetail.registration_no,
        JobDetail.advertisers_description,
        JobDetail.formatted_date,
        JobDetail.country_code,
        JobDetail.date,
        JobDetail.time,
        JobDetail.keyword
    ).all()

    # Convert query result to a dataframe
    data = pd.DataFrame([{
        'id': q.id,
        'job_title': q.job_title,
        'company_name': q.company_name,
        'company_rating': q.company_rating,
        'teaser': q.teaser,
        'role': q.role,
        'location': q.location,
        'bullet_points': q.bullet_points,
        'subclass_description': q.subclass_description,
        'employment_type': q.employment_type,
        'low_salary': q.low_salary,
        'high_salary': q.high_salary,
        'ave_salary': q.ave_salary,
        'extra_salarydesc': q.extra_salarydesc,
        'formatted_date': q.formatted_date,
        'states': q.states,
        'job_details': q.job_details,
        'registration_no': q.registration_no,
        'advertisers_description': q.advertisers_description,
        'country_code': q.country_code,
        'date': q.date,
        'time': q.time,
        'keyword': q.keyword
    } for q in query])

    # List of keywords to filter
    keywords_to_filter = [
        "powershell", "c#", "bash", "typescript", "powerbi", "rust", "golang", "c++", "c",
        "python", "sql", "java", "javascript", "html", "css", "php", "xml", "jquery",
        "json", "vb", "reactjs", "abap", "ajax", "kotlin", "angularjs"
    ]

    # Function to filter keywords
    def filter_keywords(keywords, filter_list):
        return [kw for kw in keywords.split(', ') if kw in filter_list]

    # Apply the filter function to the 'keyword' column
    data['filtered_keywords'] = data['keyword'].apply(
        lambda x: ', '.join(filter_keywords(x, keywords_to_filter)) if pd.notnull(x) and x.strip() != '' else ''
    )

    # Filter out the entries with empty filtered keywords
    filtered_data = data[data['filtered_keywords'] != '']
    

    # Convert filtered data back to a list of dictionaries for easier iteration in the template
    job_details = filtered_data.to_dict(orient='records')

    return job_details, filtered_data

# all_keyword_counts_df here is for all keyword and its count
def keyword_counts_all():
    with db.session.no_autoflush:
        # Query to get the job details
        query = db.session.query(
            JobDetail.id,
            JobDetail.keyword,
        ).all()

        # Convert query result to a dataframe
        data = pd.DataFrame([{
            'id': q.id,
            'keyword': q.keyword,
        } for q in query])

    ## Process the data to count the keywords
    total_count,all_keyword_counts_df = counterFuncAll(data)

    return total_count,all_keyword_counts_df

def counterFuncAll(data):
    # Extract all keywords into a single list
    all_keywords = data['keyword'].dropna().apply(lambda x: x.split(', ')).sum()

    # Count the occurrences 
    keyword_counts = Counter(all_keywords)

    # Calculate the total count of all keywords
    total_count = sum(keyword_counts.values())

    # Convert the counts to a dataframe for better display
    keyword_counts_all_df = pd.DataFrame(keyword_counts.items(), columns=['Keyword', 'Count']).sort_values(by='Count', ascending=False)

    # return keyword_counts_df, total_count, filtered_keywords
    return  total_count,keyword_counts_all_df

def create_network_graph():
    frequent_itemsets_df=frequentItemsets()

    # Create a network graph
    G_itemsets = nx.Graph()

    for _, row in frequent_itemsets_df.iterrows():
        items = row['itemsets'].split(", ")
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                G_itemsets.add_edge(items[i], items[j], weight=row['support'])

    pos = nx.spring_layout(G_itemsets)
    edge_x = []
    edge_y = []
    edges = []
    for edge in G_itemsets.edges():
        x0, y0 = pos[edge[0]]
        x1, y1 = pos[edge[1]]
        edge_x.append(x0)
        edge_x.append(x1)
        edge_x.append(None)
        edge_y.append(y0)
        edge_y.append(y1)
        edge_y.append(None)
        edges.append((edge[0], edge[1]))

    edge_trace = go.Scatter(
        x=edge_x, y=edge_y,
        line=dict(width=0.5, color='#888'),
        hoverinfo='none',
        mode='lines',
        name='edges')

    node_x = []
    node_y = []
    node_text = []
    node_color = []
    node_degree = dict(G_itemsets.degree())
    max_degree = max(node_degree.values())  # Find the max degree for colorscale

    for node in G_itemsets.nodes():
        x, y = pos[node]
        node_x.append(x)
        node_y.append(y)
        node_text.append(node)
        node_color.append(node_degree[node])  # Use the degree as the color value

    custom_colorscale = [
        [0, 'lightblue'],
        [1, 'darkblue']
    ]

    node_trace = go.Scatter(
        x=node_x, y=node_y,
        mode='markers+text',
        text=node_text,
        textposition="top center",
        hoverinfo='text',
        marker=dict(
            showscale=True,
            colorscale=custom_colorscale,
            cmin=0,  # Set consistent min value for colorscale
            cmax=max_degree,  # Set consistent max value for colorscale
            color=node_color,
            size=10,
            colorbar=dict(
                thickness=15,
                title=dict(text='Node Connections', side='right'),
                xanchor='left'
            ),
            line_width=2),
        name='nodes')

    fig = go.Figure(data=[edge_trace, node_trace],
                    layout=go.Layout(
                        title=dict(text='Relationships Between skills in Frequent Itemsets', font=dict(size=16)),
                        showlegend=False,
                        hovermode='closest',
                        margin=dict(b=20, l=5, r=5, t=40),
                        annotations=[dict(
                            text="Click on a node to see its connections",
                            showarrow=False,
                            xref="paper", yref="paper",
                            x=0.005, y=-0.002)],
                        xaxis=dict(showgrid=False, zeroline=False),
                        yaxis=dict(showgrid=False, zeroline=False))
                    )

    # Prepare data to send to the frontend
    graph_data = {
        'graphJSON': plotly.io.to_json(fig),
        'edges': edges,
        'node_color': node_color,  # Include node color values
        'cmin': 0,  # Include min value for colorscale
        'cmax': max_degree,  # Include max value for colorscale
        'colorscale': custom_colorscale  # Include custom colorscale
    }

    return graph_data

def get_skill_recommendation(user_skills):
    # Ensure user_skills is a set
    user_skills = set(user_skills.split(', '))
    # Load the data from the database
    with db.session.no_autoflush:
        dataAR = AssociationRules.query.all()

    # Process data
    association_data = process_data_association(dataAR)

    # Filter rules where the antecedents are a subset of user_skills
    filtered_rules = [row for row in association_data if row['antecedents'].issubset(user_skills)]

    # Initialize a dictionary to store recommendations with their support values
    recommendations_with_support = defaultdict(float)

    # Iterate over the filtered rules to collect recommendations and their max support values
    for row in filtered_rules:
        new_skills = row['consequents'].difference(user_skills)
        for skill in new_skills:
            recommendations_with_support[skill] = max(recommendations_with_support[skill], row['support'])

    # Convert the dictionary to a sorted list of tuples based on support values
    sorted_recommendations = sorted(recommendations_with_support.items(), key=lambda item: item[1], reverse=True)

    # Extract only the top 5 recommended skills (without their support values)
    top_5_recommendations = [skill for skill, _ in sorted_recommendations[:5]]

    return top_5_recommendations

def process_data_association(data):
    processed_data = []
    for row in data:
        antecedents = row.antecedents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        antecedents = set(antecedents)  # Convert to set
        consequents = row.consequents.replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")
        consequents = set(consequents)  # Convert to set

        confidence = row.confidence
        support = row.support

        processed_data.append({
            'antecedents': antecedents,
            'consequents': consequents,
            'confidence': confidence,
            'support': support
        })
    return processed_data

def jobDetailsQueryToDF():
    with db.session.no_autoflush:
        # Query to get the job details
        query = db.session.query(
        JobDetail.id,
        JobDetail.job_title,
        JobDetail.company_name,
        JobDetail.company_rating,
        JobDetail.teaser,
        JobDetail.role,
        JobDetail.location,
        JobDetail.bullet_points,
        JobDetail.subclass_description,
        JobDetail.employment_type,
        JobDetail.low_salary,
        JobDetail.high_salary,
        JobDetail.ave_salary,
        JobDetail.extra_salarydesc,
        JobDetail.formatted_date,
        JobDetail.states,
        JobDetail.job_details,
        JobDetail.registration_no,
        JobDetail.advertisers_description,
        JobDetail.formatted_date,
        JobDetail.country_code,
        JobDetail.date,
        JobDetail.time,
        JobDetail.keyword
    ).all()

    # Convert query result to a dataframe
    datadf = pd.DataFrame([{
        'id': q.id,
        'job_title': q.job_title,
        'company_name': q.company_name,
        'company_rating': q.company_rating,
        'teaser': q.teaser,
        'role': q.role,
        'location': q.location,
        'bullet_points': q.bullet_points,
        'subclass_description': q.subclass_description,
        'employment_type': q.employment_type,
        'low_salary': q.low_salary,
        'high_salary': q.high_salary,
        'ave_salary': q.ave_salary,
        'extra_salarydesc': q.extra_salarydesc,
        'formatted_date': q.formatted_date,
        'states': q.states,
        'job_details': q.job_details,
        'registration_no': q.registration_no,
        'advertisers_description': q.advertisers_description,
        'country_code': q.country_code,
        'date': q.date,
        'time': q.time,
        'keyword': q.keyword
    } for q in query])

    return datadf

@views.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    personalDetails = User.query.filter_by(id=current_user.id).first()
    details = userDetails.query.filter_by(user_id=current_user.id).all()
    
    user_PersonalDetails = {
        'email': personalDetails.email if personalDetails else '',
        'firstName': personalDetails.firstName if personalDetails else '',
        'lastName': personalDetails.lastName if personalDetails else '',
        'password': personalDetails.password if personalDetails else '',
        'image_path': personalDetails.image_path if personalDetails else 'images/default.png',  # Default image if none uploaded
        'phoneNum': personalDetails.phoneNum if personalDetails else '',
        'address': personalDetails.address if personalDetails else '',
        'github': personalDetails.github if personalDetails else '',
        'instagram': personalDetails.instagram if personalDetails else '',
        'facebook': personalDetails.facebook if personalDetails else '',
        'linkedin': personalDetails.linkedin if personalDetails else '',
        'x': personalDetails.x if personalDetails else ''
    }

    user_preferences = [{
        'skills': new_details.skills.lower() if new_details.skills else '',
        'location': new_details.location.lower() if new_details.location else '',
        'employment_type': new_details.employmentType.lower() if new_details.employmentType else '',
        'role': new_details.role.split(', ') if new_details.role else [],
        'subclass_description': new_details.category.split(', ') if new_details.category else []
    } for new_details in details]

    role_list = [role for details in user_preferences for role in details['role']]
    category_list = [category for details in user_preferences for category in details['subclass_description']]

    return render_template('profile.html', user=current_user, user_preferences=user_preferences, user_PersonalDetails=user_PersonalDetails, role_list=role_list, category_list=category_list)

@views.route('/updateDetails', methods=['GET', 'POST'])
@login_required
def update_details():
    user_details = userDetails.query.filter_by(user_id=current_user.id).first()
    if user_details is None:
        flash('Please set up your details first.', category='error')
        return redirect(url_for('views.details'))
    
    datadf = jobDetailsQueryToDF()
    dataSubclass = datadf.groupby('subclass_description').size().reset_index()['subclass_description'].tolist()
    dataRole = datadf.groupby('role').size().reset_index()['role'].tolist()
    _, keyword_counts_all_df = keyword_counts_all()
    keywords = keyword_counts_all_df['Keyword'].tolist()

    if request.method == 'POST':
        fieldOfStudy = request.form.get('fieldOfStudy')
        qualification = request.form.get('quali')
        if not qualification or qualification.lower() == 'null':
            qualification = request.form.get('other-quali')
        location = request.form.get('location')
        yearsOfExp = request.form.get('yearsOfExp')
        employmentType = request.form.get('employmentType')
        skills = request.form.getlist('skills')
        subclass_desc = request.form.getlist('dataSubclass')
        role = request.form.getlist('dataRole')

        if all(skill == "" for skill in skills):
            skills_merged = ""
        else:
            skills_merged = ', '.join(skill for skill in skills if skill != "")

        if all(s == "" for s in subclass_desc):
            category_merged = ""
        else:
            category_merged = ', '.join(s for s in subclass_desc if s != "")

        if all(r == "" for r in role):
            role_merged = ""
        else:
            role_merged = ', '.join(r for r in role if r != "")

        user_details.skills = skills_merged
        user_details.fieldOfStudy = fieldOfStudy
        user_details.location = location
        user_details.role = role_merged
        user_details.category = category_merged
        user_details.employmentType = employmentType
        user_details.qualification = qualification
        user_details.yearsOfExp = yearsOfExp

        db.session.commit()
        flash('Details Updated!', category='success')
        
    return render_template('updateDetails.html', user=current_user, user_details=user_details, dataSubclass=dataSubclass, dataRole=dataRole, keywords=keywords)


@views.route('/mencuba', methods=['GET', 'POST'])
@login_required
def mencuba():
    return render_template('sign_up.html', user=current_user)

@views.route('/update_profile', methods=['POST'])
def update_profile():
    if request.method == 'POST':
        personalDetails = User.query.filter_by(id=current_user.id).first()
    
    if personalDetails:
            personalDetails.firstName = request.form['firstName']
            personalDetails.lastName = request.form['lastName']
            personalDetails.email = request.form['email']
            personalDetails.phoneNum = request.form['phoneNum']
            personalDetails.address = request.form['address']
            
            try:
                db.session.commit()
                flash('Profile updated successfully!', 'success')
            except:
                db.session.rollback()
                flash('Error updating profile.', 'danger')
        
    return redirect(url_for('views.profile'))

@views.route('/update_social_links', methods=['POST'])
def update_social_links():
    user_id = current_user.id  
    user = db.session.get(User, user_id)
    user.github = request.form.get('github')
    user.x = request.form.get('x')
    user.instagram = request.form.get('instagram')
    user.facebook = request.form.get('facebook')
    user.linkedin = request.form.get('linkedin')
    db.session.commit()
    flash('Social media links updated successfully!', 'success')
    return redirect(url_for('views.profile'))  # Redirect to the profile page


@views.route('/preferences')
@login_required
def preferences():
    user_id = current_user.id
    user_details = userDetails.query.filter_by(user_id=user_id).first()

    if user_details:
        # Check if any attribute in user_details is not empty
        if any(getattr(user_details, attr) for attr in vars(user_details) if attr != 'user_id'):
            return redirect(url_for('views.update_details'))
        else:
            return redirect(url_for('views.details'))
    else:
        return redirect(url_for('views.details'))

    # fieldOfStudy = request.form.get('fieldOfStudy')
    # qualification = request.form.get('quali')  # Retrieve custom location if 'other' is selected
    # if not qualification or qualification.lower() == 'null':
    #   qualification = request.form.get('other-quali')
    # location = request.form.get('location')
    # yearsOfExp = request.form.get('yearsOfExp')
    # employmentType = request.form.get('employmentType')
    # skills = request.form.getlist('skills')  # Retrieve list of selected skills (ni multiple option)
    # subclass_desc = request.form.getlist('dataSubclass')
    # role = request.form.getlist('dataRole')

    # # Check if skills list contains only empty values
    # if all(skill == "" for skill in skills):
    #     skills_merged = ""
    # else:
    #     skills_merged = ', '.join(skill for skill in skills if skill != "")

    # # Check if subclass_desc list contains only empty values
    # if all(s == "" for s in subclass_desc):
    #     category_merged = ""
    # else:
    #     category_merged = ', '.join(s for s in subclass_desc if s != "")

    # # Check if role list contains only empty values
    # if all(r == "" for r in role):
    #     role_merged = ""
    # else:
    #     role_merged = ', '.join(r for r in role if r != "")

    # form_data = {
    #         "fieldOfStudy": fieldOfStudy,
    #         "qualification": qualification,
    #         "location": location,
    #         "yearsOfExp": yearsOfExp,
    #         "employmentType": employmentType,
    #         "skills": skills_merged,
    #         "subclass_desc": category_merged,
    #         "role": role_merged
    #     }

    # return jsonify(form_data)
