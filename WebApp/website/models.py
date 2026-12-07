import csv
from . import db
from flask_login import UserMixin
from sqlalchemy.sql import func
from datetime import datetime
from .config import DATA_DIR

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True)
    password = db.Column(db.String(300))
    firstName = db.Column(db.String(150))
    lastName = db.Column(db.String(150))
    phoneNum = db.Column(db.String(50))
    address = db.Column(db.Text)
    github = db.Column(db.String(300), nullable=True)
    x = db.Column(db.String(300), nullable=True)
    instagram = db.Column(db.String(300), nullable=True)
    facebook = db.Column(db.String(300), nullable=True)
    linkedin = db.Column(db.String(300), nullable=True)
    image_path = db.Column(db.String(300), nullable=True)
    # password reset: only a hash of the emailed code is stored; expiry is naive UTC
    reset_code_hash = db.Column(db.String(300), nullable=True)
    reset_code_expires = db.Column(db.DateTime, nullable=True)
    reset_attempts = db.Column(db.Integer, default=0, nullable=True)
    details = db.relationship('userDetails') # foreign key to associate userDetails with user 


class userDetails(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location = db.Column(db.String(100))
    fieldOfStudy = db.Column(db.Text)
    role = db.Column(db.String(200))
    category = db.Column(db.String(200))
    employmentType = db.Column(db.String(200))
    skills = db.Column(db.String(200))
    qualification = db.Column(db.String(200))
    yearsOfExp = db.Column(db.Integer)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id')) # foreign key to associate user_details with user

dashboardFilePath = DATA_DIR / "new_df_dashboard.csv"
class dashboard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    keyword = db.Column(db.Text)
    lowSalary = db.Column(db.Float)
    highSalary = db.Column(db.Float)
    aveSalary = db.Column(db.Float)
    count = db.Column(db.Integer)

def populateDashboard(dashboardFilePath):
    with open(dashboardFilePath, 'r', encoding='utf-8') as file:
        csv_reader = csv.DictReader(file)
        for row in csv_reader:
            entry=dashboard(
                keyword = row['keyword'],
                lowSalary = float(row['low_salary']),
                highSalary = float(row['high_salary']),
                aveSalary = float(row['ave_salary']),
                count = row['count']
            )
            db.session.add(entry)
        db.session.commit()

dashboardProgLang_filePath = DATA_DIR / "new_df_dashboard_programmingLanguage.csv"
class dashboardProgLang(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    keyword = db.Column(db.String(250))
    lowSalary = db.Column(db.Float)
    highSalary = db.Column(db.Float)
    aveSalary = db.Column(db.Float)
    noOfJobs = db.Column(db.Integer)
  
def populateDashboardProgLang(dashboardProgLang_filePath):
    with open(dashboardProgLang_filePath, 'r', encoding='utf-8') as file:
        csv_reader = csv.DictReader(file)
        for row in csv_reader:
            entry = dashboardProgLang(
                keyword = row['keyword'],
                lowSalary = float(row['low_salary']),
                highSalary = float(row['high_salary']),
                aveSalary = float(row['ave_salary']),
                noOfJobs = row['count']
            )
            db.session.add(entry)
        db.session.commit()

csv_file_path = DATA_DIR / "DataAfterCleanAndPreprocess.csv"
class JobDetail(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    job_link = db.Column(db.Text)
    job_title = db.Column(db.Text)
    company_name = db.Column(db.Text)
    company_rating = db.Column(db.Float)
    teaser = db.Column(db.Text)
    role = db.Column(db.Text)
    location = db.Column(db.String(255))
    bullet_points = db.Column(db.Text)
    subclass_description = db.Column(db.Text)
    employment_type = db.Column(db.String(50))
    low_salary = db.Column(db.Float)
    high_salary = db.Column(db.Float)
    ave_salary = db.Column(db.Float)
    extra_salarydesc = db.Column(db.String(50))
    formatted_date = db.Column(db.DateTime)
    states = db.Column(db.String(50))
    job_details = db.Column(db.Text)
    registration_no = db.Column(db.Text)
    advertisers_description = db.Column(db.Text)
    country_code = db.Column(db.String(255))
    date = db.Column(db.Date)
    time = db.Column(db.Time)
    keyword = db.Column(db.Text) 


def populate_database(csv_file_path):
    with open(csv_file_path, 'r', encoding='utf-8') as file:
        csv_reader = csv.DictReader(file)
        for row in csv_reader:
            job = JobDetail(
                    job_link=row['Job_Link'],
                    job_title=row['cleaned_Job_Title'],
                    company_name=row['Company_Name'],
                    company_rating=float(row['rating']) if row['rating'] else 0,
                    teaser=row['Teaser'],
                    role=row['Role'],
                    location=row['Location'],
                    bullet_points=row['Bullet_Points'],
                    subclass_description=row['SubClass_Description'],
                    employment_type=row['Employment_Type'],
                    low_salary=float(row['low_salary']) if row['low_salary'] else 0,
                    high_salary=float(row['high_salary']) if row['high_salary'] else 0,
                    ave_salary=float(row['ave_salary']) if row['ave_salary'] else 0,
                    extra_salarydesc=row['extra_salarydesc'] if row['extra_salarydesc'] else None,
                    states=row['states'] if row['states'] else None,
                    job_details=row['Job_Details'],
                    registration_no=row['Registration_No'],
                    advertisers_description=row['Advertisers_Description'],
                    country_code=row['Country_Code'],
                    formatted_date=datetime.strptime(row['formatted_date'], '%Y-%m-%d %H:%M:%S') if row['formatted_date'] else None,
                    date=datetime.strptime(row['date'], '%Y-%m-%d').date() if row['date'] else None,
                    time=datetime.strptime(row['time'], '%H:%M:%S').time() if row['time'] else None,
                    keyword=row['keyword'] if row['keyword'] else None
                )
            db.session.add(job)
        db.session.commit()

associationFilePath = DATA_DIR / "newAssociationRules.csv"
class AssociationRules(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    antecedents = db.Column(db.String(100))
    consequents = db.Column(db.String(100))
    antecedent_support = db.Column(db.Float)
    consequent_support = db.Column(db.Float)
    support = db.Column(db.Float)
    confidence = db.Column(db.Float)
    lift = db.Column(db.Float)
    leverage = db.Column(db.Float)
    conviction = db.Column(db.Float)
    zhangs_metric = db.Column(db.Float)

def populateAssociationRules(associationFilePath):
    with open(associationFilePath, 'r', encoding='utf-8') as file:
        csv_reader = csv.DictReader(file)
        for row in csv_reader:
            data = AssociationRules(
                antecedents = row['antecedents'],
                consequents = row['consequents'],
                antecedent_support = row['antecedent support'],
                consequent_support = row['consequent support'],
                support = row['support'],
                confidence = row['confidence'],
                lift = row['lift'],
                leverage = row['leverage'],
                conviction = row['conviction'],
                zhangs_metric = row['zhangs_metric']
            )
            db.session.add(data)
        db.session.commit()

associationProgLangFilePath = DATA_DIR / "new_associationRulesProgLang.csv"
class AssociationRulesProgLang(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    antecedents = db.Column(db.String(100))
    consequents = db.Column(db.String(100))
    antecedent_support = db.Column(db.Float)
    consequent_support = db.Column(db.Float)
    support = db.Column(db.Float)
    confidence = db.Column(db.Float)
    lift = db.Column(db.Float)
    leverage = db.Column(db.Float)
    conviction = db.Column(db.Float)
    zhangs_metric = db.Column(db.Float)

def populateAssociationProgLang(associationProgLangFilePath):
    with open(associationProgLangFilePath, 'r', encoding='utf-8') as file:
        csv_reader = csv.DictReader(file)
        for row in csv_reader:
            data = AssociationRulesProgLang(
                antecedents = row['antecedents'],
                consequents = row['consequents'],
                antecedent_support = row['antecedent support'],
                consequent_support = row['consequent support'],
                support = row['support'],
                confidence = row['confidence'],
                lift = row['lift'],
                leverage = row['leverage'],
                conviction = row['conviction'],
                zhangs_metric = row['zhangs_metric']
            )
            db.session.add(data)
        db.session.commit()

frequentItemsetsFilePath = DATA_DIR / "newFrequentItemsets.csv"
class FrequenItemsets(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    support = db.Column(db.Float)
    itemsets = db.Column(db.String(100))

def populateFrequentItemsets(frequentItemsetsFilePath):
    with open(frequentItemsetsFilePath, 'r', encoding='utf-8') as file:
        csv_reader = csv.DictReader(file)
        for row in csv_reader:
            data = FrequenItemsets(
                support = row['support'],
                itemsets = row['itemsets']
            )
            db.session.add(data)
        db.session.commit()
    