from flask import Blueprint, current_app, jsonify, render_template, request, flash, redirect, session, url_for
from .models import User
from werkzeug.security import generate_password_hash, check_password_hash # make the password more secure (check note.txt)
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from . import db
from flask_login import login_user, login_required, logout_user, current_user
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# define blueprint of the application
auth = Blueprint('auth', __name__)

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
RESET_CODE_TTL = timedelta(minutes=15)      # how long an emailed code is valid
RESET_SESSION_TTL = timedelta(minutes=15)   # how long a verified code allows setting a new password
MAX_RESET_ATTEMPTS = 5
RESET_SESSION_KEYS = ('reset_email', 'reset_verified_at')


def _utcnow():
    """Current time as a naive UTC datetime (the reset columns store naive UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def generate_verification_code():
    return f"{secrets.randbelow(10**6):06d}"


_dummy_password_hash = None


def _dummy_hash():
    """A real scrypt hash to check against when the email is unknown, so both cases take the same time."""
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = generate_password_hash(secrets.token_hex(16), method='scrypt')
    return _dummy_password_hash


@auth.route('/login', methods=['GET','POST'])
def login():
  if request.method == 'POST': # getting the email and pass from the form
    email = request.form.get('email') or ''
    password = request.form.get('password') or ''
    
    # check if the user email that sent here is valid (is the user email is in the db)
    user = User.query.filter_by(email=email).first() if email else None
    # same message for unknown email and wrong password, so the form does not reveal which accounts exist
    password_ok = check_password_hash(user.password if user and user.password else _dummy_hash(), password)
    if user and user.password and password_ok:
        flash('Logged in successfully!', category='success')
        login_user(user, remember=True)
        # redirect user to homepage
        return redirect(url_for('views.home'))
    flash('Incorrect email or password.', category='error')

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

        errors = validate_form(email, firstName, password1, password2)
        if errors:
            for error in errors:
                flash(error, category='error')
            return jsonify({'success': False, 'message': 'Validation errors occurred.'})

        if User.query.filter_by(email=email).first():
            flash('Email already exists.', category='error')
            return jsonify({'success': False, 'message': 'Email already exists.'})

        if file and file.filename and not allowed_file(file.filename):
            flash('Invalid file type. Allowed: png, jpg, jpeg, gif.', category='error')
            return jsonify({'success': False, 'message': 'Invalid file type.'})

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
    """Save an allowed image under a random name; return its URL for templates, or None."""
    if file and file.filename and allowed_file(file.filename):
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = f"{uuid.uuid4().hex}.{ext}"  # random name: uploads can never overwrite each other
        directory = os.path.join(auth.root_path, 'static', 'images', 'propic')
        try:
            os.makedirs(directory, exist_ok=True)
            file.save(os.path.join(directory, filename))
            return f"../static/images/propic/{filename}"
        except Exception as e:
            current_app.logger.error("Failed to save uploaded image: %s", e)
            return None
    return None

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS

@auth.route('/update_profilePic', methods=['POST'])
@login_required
def update_profile_pic():
    if 'profile_pic' not in request.files:
        flash('No file part', 'error')
        return redirect(url_for('views.profile'))
    file = request.files['profile_pic']
    if file.filename == '':
        flash('No selected file', 'error')
        return redirect(url_for('views.profile'))
    if not allowed_file(file.filename):
        flash('Invalid file type', 'error')
        return redirect(url_for('views.profile'))
    image_path = handle_image_upload(file)
    if not image_path:
        flash('Failed to upload image.', 'error')
        return redirect(url_for('views.profile'))
    user = db.session.get(User, current_user.id)
    user.image_path = image_path
    db.session.commit()
    flash('Profile picture updated successfully!', 'success')
    return redirect(url_for('views.profile'))

def send_email(to_email, subject, content):
    """Send an HTML mail using the MAIL_* settings. Returns a status string and never raises on SMTP errors."""
    config = current_app.config
    host = config.get('MAIL_SERVER')
    username = config.get('MAIL_USERNAME')
    password = config.get('MAIL_PASSWORD')

    if not (host and username and password):
        if current_app.debug or current_app.testing:
            # local development only: show the message (e.g. the verification code) so password resets still work
            current_app.logger.warning(
                "Mail is not configured (MAIL_SERVER/MAIL_USERNAME/MAIL_PASSWORD); not sending %r to %s. Message: %s",
                subject, to_email, content)
        else:
            current_app.logger.warning(
                "Mail is not configured (MAIL_SERVER/MAIL_USERNAME/MAIL_PASSWORD); not sending %r.", subject)
        return "Mail not configured"

    sender = config.get('MAIL_SENDER') or username
    port = int(config.get('MAIL_PORT') or 587)
    use_tls = config.get('MAIL_USE_TLS', True)

    msg = MIMEMultipart()
    msg['From'] = sender
    msg['To'] = to_email
    msg['Subject'] = subject
    msg.attach(MIMEText(content, 'html'))

    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            if use_tls:
                server.starttls()
            server.login(username, password)
            server.sendmail(sender, to_email, msg.as_string())
        return "Email sent successfully"
    except (smtplib.SMTPException, OSError) as e:
        current_app.logger.error("Sending mail %r failed: %s", subject, e)
        return str(e)


def _clear_reset_session():
    for key in RESET_SESSION_KEYS:
        session.pop(key, None)


def _verified_reset_user():
    """The user whose code was verified in this session within RESET_SESSION_TTL, else None."""
    email = session.get('reset_email')
    verified_at = session.get('reset_verified_at')
    if not email or not verified_at:
        return None
    try:
        verified_at = datetime.fromisoformat(verified_at)
    except (TypeError, ValueError):
        return None
    if not (verified_at <= _utcnow() < verified_at + RESET_SESSION_TTL):
        return None
    return User.query.filter_by(email=email).first()


@auth.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email') or ''
        if not email.strip():
            flash('Please enter your email address.', 'danger')
            return render_template('forgot_password.html')
        _clear_reset_session()
        user = User.query.filter_by(email=email).first()
        if user:
            verification_code = generate_verification_code()
            user.reset_code_hash = generate_password_hash(verification_code, method='scrypt')
            user.reset_code_expires = _utcnow() + RESET_CODE_TTL
            user.reset_attempts = 0
            db.session.commit()

            send_email(user.email, 'Your Verification Code', f'<strong>Your code is {verification_code}</strong>')
        # same response for unknown emails, so the form does not reveal which accounts exist
        flash('If an account exists for that email, a verification code has been sent.', 'info')
        return redirect(url_for('auth.verify_code', email=email))
    return render_template('forgot_password.html')

@auth.route('/verify_code', methods=['GET', 'POST'])
def verify_code():
    if request.method == 'POST':
        email = request.args.get('email')
        user = User.query.filter_by(email=email).first() if email else None
        if user is None or not user.reset_code_hash:
            flash('Invalid verification code', 'danger')
            return render_template('verify_code.html')

        expired = user.reset_code_expires is None or _utcnow() >= user.reset_code_expires
        if expired or (user.reset_attempts or 0) >= MAX_RESET_ATTEMPTS:
            flash('This verification code has expired or too many attempts were made. Please request a new code.',
                  'danger')
            return redirect(url_for('auth.forgot_password'))

        code = (request.form.get('code') or '').strip()
        if not re.fullmatch(r'[0-9]{6}', code) or not check_password_hash(user.reset_code_hash, code):
            user.reset_attempts = (user.reset_attempts or 0) + 1
            db.session.commit()
            flash('Invalid verification code', 'danger')
            return render_template('verify_code.html')

        user.reset_code_hash = None
        user.reset_code_expires = None
        user.reset_attempts = 0
        db.session.commit()
        session['reset_email'] = user.email
        session['reset_verified_at'] = _utcnow().isoformat()
        return redirect(url_for('auth.reset_password'))
    return render_template('verify_code.html')

@auth.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    user = _verified_reset_user()
    if user is None:
        _clear_reset_session()
        flash('Please verify the code sent to your email before resetting your password.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    if request.method == 'POST':
        new_password = request.form.get('password') or ''
        if len(new_password) < 7:
            flash('Password must be at least 7 characters.', 'danger')
            return render_template('reset_password.html')
        if 'confirm_password' in request.form and request.form.get('confirm_password') != new_password:
            flash("Passwords don't match.", 'danger')
            return render_template('reset_password.html')
        user.password = generate_password_hash(new_password, method='scrypt')
        db.session.commit()
        _clear_reset_session()
        flash('Password updated successfully', 'success')
        return redirect(url_for('auth.login'))
    return render_template('reset_password.html')
