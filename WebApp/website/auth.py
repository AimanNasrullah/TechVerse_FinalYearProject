from flask import Blueprint, jsonify, render_template, request, flash, redirect, url_for
from .models import User
from werkzeug.security import generate_password_hash, check_password_hash # make the password more secure (check note.txt)
from werkzeug.utils import secure_filename
import os
from . import db
from flask_login import login_user, login_required, logout_user, current_user
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import random

# from main import app

# define blueprint of the application
auth = Blueprint('auth', __name__)

@auth.route('/login', methods=['GET','POST'])
def login():
  if request.method == 'POST': # getting the email and pass from the form
    email = request.form.get('email')
    password = request.form.get('password')
    
    # check if the user email that sent here is valid (is the user email is in the db)
    user = User.query.filter_by(email=email).first()
    if user:
      # check the pass that user typed in (sent here) is equal to the hash that is stored on the server
      if check_password_hash(user.password, password):
        flash('Logged in successfully!', category='success')
        login_user(user, remember=True)
        # redirect user to homepage
        return redirect(url_for('views.home'))
      else:
        flash('Incorrect password, try again.', category='error')
    else:
      # user does not exist
      flash('Email does not exist.', category='error')

  return render_template('login.html', user=current_user)

@auth.route('/logout')
@login_required # decorator, make sure we cannot access this page/route unless the user is locked in
def logout():
  logout_user()
  return redirect(url_for('auth.login')) # auth blueprint , login = login.html

@auth.route('/sign-up', methods=['GET', 'POST'])
def sign_up():
    if request.method == 'POST':
        email = request.form.get('email')
        firstName = request.form.get('firstName')
        lastName = request.form.get('lastName')
        phoneNum = request.form.get('phoneNum')
        address = request.form.get('address')
        github = request.form.get('github')
        instagram = request.form.get('instagram')
        facebook = request.form.get('facebook')
        linkedin = request.form.get('linkedin')
        x = request.form.get('x')
        password1 = request.form.get('password1')
        password2 = request.form.get('password2')
        file = request.files.get('image')

        # Debugging output to ensure form data is received
        print(f"Debug: email={email}, firstName={firstName}, phoneNum={phoneNum}, address={address}, github={github}, instagram={instagram}, facebook={facebook}, linkedin={linkedin}, password1={password1}, password2={password2}, file={file}")

        errors = validate_form(email, firstName, password1, password2)
        if errors:
            for error in errors:
                flash(error, category='error')
            return jsonify({'success': False, 'message': 'Validation errors occurred.'})

        if User.query.filter_by(email=email).first():
            flash('Email already exists.', category='error')
            return jsonify({'success': False, 'message': 'Email already exists.'})

        image_url = handle_image_upload(file)
        if image_url is None and file:
            flash('Failed to upload image.', category='error')
            return jsonify({'success': False, 'message': 'Failed to upload image.'})
        
        new_user = User(
            email=email, 
            firstName=firstName,
            lastName=lastName, 
            phoneNum=phoneNum, 
            address=address,
            github=github,
            instagram=instagram,
            facebook=facebook,
            linkedin=linkedin,
            x=x,
            password=generate_password_hash(password1, method='scrypt'), 
            image_path=image_url
        )
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user, remember=True)
        flash('Account created!', category='success')
        return jsonify({'success': True, 'message': 'Account created successfully.'})

    return render_template('sign_up.html', user=current_user)

def validate_form(email, firstName, password1, password2):
    errors = []
    print(f"Debug: email={email}, name={firstName}, password1={password1}, password2={password2}")  # Debugging output
    if not email or len(email) < 4:
        errors.append('Email must be greater than 3 characters.')
    if not firstName or len(firstName) < 2:
        errors.append('Name must be greater than 1 character.')
    if not password1 or not password2 or password1 != password2:
        errors.append('Passwords don\'t match.')
    if not password1 or len(password1) < 7:
        errors.append('Password must be at least 7 characters.')
    return errors

def handle_image_upload(file):
    if file and file.filename != '':
        filename = secure_filename(file.filename)
        directory = os.path.join(auth.root_path, 'static', 'images', 'propic')
        if not os.path.exists(directory):
            os.makedirs(directory)
        file_path = os.path.join(directory, filename)
        try:
            file.save(file_path)
            return f"../static/images/propic/{filename}"
        except Exception as e:
            print(f"Error uploading file: {e}")
            return None
    return None

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'png', 'jpg', 'jpeg', 'gif'}

@auth.route('/update_profilePic', methods=['POST'])
def update_profile_pic():
    if 'profile_pic' not in request.files:
        flash('No file part', 'error')
        return redirect(request.url)  # Redirect back to the profile page
    file = request.files['profile_pic']
    if file.filename == '':
        flash('No selected file', 'error')
        return redirect(request.url)  # Redirect back to the profile page
    if file and allowed_file(file.filename):
        image_path = handle_image_upload(file)
        if image_path:
            # Update user's profile picture in the database
            user_id = current_user.id  # Assume you have current_user from Flask-Login
            user = db.session.get(User, user_id)
            user.image_path = image_path
            db.session.commit()
            flash('Profile picture updated successfully!', 'success')
            return redirect(url_for('views.profile'))  # Redirect to the profile page
        else:
            flash('Failed to upload image.', 'error')
            return redirect(request.url)  # Redirect back to the profile page
    flash('Invalid file type', 'error')
    return redirect(request.url)  # Redirect back to the profile page (as it is the current page)

def send_email(to_email, subject, content):
    from_email = 'nasrullah.zull@gmail.com'
    
    msg = MIMEMultipart()
    msg['From'] = from_email
    msg['To'] = to_email
    msg['Subject'] = subject
    msg.attach(MIMEText(content, 'html'))

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(from_email)
        server.sendmail(from_email, to_email, msg.as_string())
        server.quit()
        return "Email sent successfully"
    except Exception as e:
        return str(e)
    
@auth.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form['email']
        user = User.query.filter_by(email=email).first()
        if user:
            verification_code = random.randint(1000, 9999)
            user.verification_code = verification_code
            db.session.commit()

            send_email(user.email, 'Your Verification Code', f'<strong>Your code is {verification_code}</strong>')
            return redirect(url_for('auth.verify_code', email=email))
        else:
            flash('Email does not exist', 'danger')
    return render_template('forgot_password.html')

@auth.route('/verify_code', methods=['GET', 'POST'])
def verify_code():
    email = request.args.get('email')
    user = User.query.filter_by(email=email).first()
    if request.method == 'POST':
        code = request.form['code']
        if user.verification_code == int(code):
            return redirect(url_for('reset_password', email=email))
        else:
            flash('Invalid verification code', 'danger')
    return render_template('verify_code.html')

@auth.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    email = request.args.get('email')
    user = User.query.filter_by(email=email).first()
    if request.method == 'POST':
        new_password = request.form['password']
        user.password = generate_password_hash(new_password, method='scrypt')
        user.verification_code = None  # Clear the verification code after resetting password
        db.session.commit()
        flash('Password updated successfully', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html')