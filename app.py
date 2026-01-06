import os
import hashlib
import json
from flask import Flask, render_template, request, redirect, url_for, flash, send_file, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, UserMixin, login_user, logout_user, current_user, login_required
from flask_sqlalchemy import SQLAlchemy
from config import Config
from tempfile import NamedTemporaryFile
from datetime import datetime # <-- FIXED: Necessary for formatting current time in reports

# --- 1. Initialization ---
app = Flask(__name__)
app.config.from_object(Config)

# Setup Database (SQLAlchemy) and Login Manager
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'warning'

# Ensure temporary upload folder exists
if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

# --- 2. Database Models ---

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        # Werkzeug handles bcrypt verification internally
        return check_password_hash(self.password_hash, password)

class HashRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    filename = db.Column(db.String(255))
    computed_hash = db.Column(db.String(40))
    timestamp = db.Column(db.DateTime, default=db.func.now())

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# Create database tables upon first request context
with app.app_context():
    db.create_all()


# --- 3. Core Hashing Logic (Reusable Function) ---

def compute_sha1_hash(file_stream):
    """Computes SHA-1 hash from a file stream (or path if needed)."""
    sha1 = hashlib.sha1()
    chunk_size = 4096
    
    # Reset stream pointer to beginning
    file_stream.seek(0)
    
    while True:
        chunk = file_stream.read(chunk_size)
        if not chunk:
            break
        sha1.update(chunk)
    
    # Reset stream pointer again for any potential downstream processing
    file_stream.seek(0)
    return sha1.hexdigest()

def compute_text_sha1(text):
    """Computes SHA-1 hash of raw text."""
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


# --- 4. Routes: Authentication (Implemented using HTML forms) ---

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user:
            flash('Username already exists.', 'danger')
        else:
            new_user = User(username=username)
            new_user.set_password(password)
            db.session.add(new_user)
            db.session.commit()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash('Invalid username or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# --- 5. Routes: Core Functionality ---

@app.route('/', methods=['GET', 'POST'])
@login_required
def index():
    # Feature 4 & 6: Text Input Mode (Updated with Verification Logic)
    if request.method == 'POST' and 'raw_text' in request.form:
        raw_text = request.form.get('raw_text')
        ref_hash = request.form.get('ref_text_hash', '').strip().lower() # <-- CAPTURE REF HASH

        if not raw_text:
            flash('Text input cannot be empty.', 'warning')
            return render_template('index.html')

        computed_hash = compute_text_sha1(raw_text)

        verified = 'N/A'
        if ref_hash and computed_hash:
            verified = 'MATCH' if computed_hash == ref_hash else 'MISMATCH'

        # Save record
        record = HashRecord(user_id=current_user.id, filename='[Text Input]', computed_hash=computed_hash)
        db.session.add(record)
        db.session.commit()

        return render_template('results.html', results=[
            # PASS VERIFICATION RESULT
            {'filename': '[Text Input]', 'computed_hash': computed_hash, 'verified': verified}
        ])

    # Core MVP: Single File Upload
    if request.method == 'POST' and 'upload_file' in request.files:
        file = request.files.get('upload_file')
        ref_hash = request.form.get('ref_hash', '').strip().lower()

        if not file or file.filename == '':
            flash('No file selected.', 'warning')
            return redirect(request.url)

        # Compute hash directly from the file stream (more efficient than saving/reading)
        computed_hash = compute_sha1_hash(file.stream)
        
        verified = 'N/A'
        if ref_hash and computed_hash:
            verified = 'MATCH' if computed_hash == ref_hash else 'MISMATCH'
        
        # Save record
        record = HashRecord(user_id=current_user.id, filename=file.filename, computed_hash=computed_hash)
        db.session.add(record)
        db.session.commit()

        return render_template('results.html', results=[
            {'filename': file.filename, 'computed_hash': computed_hash, 'verified': verified}
        ])

    return render_template('index.html')


@app.route('/batch', methods=['GET', 'POST'])
@login_required
def batch_upload():
    if request.method == 'POST':
        results = []
        files = request.files.getlist('files[]')
        
        if not files:
            # Return empty list for AJAX if no files
            return jsonify(results)

        # Separate files into data files and checksum files (.sha1)
        data_files = {}
        checksum_files = {}
        
        for file in files:
            if file.filename.endswith('.sha1'):
                # Read the expected hash from the .sha1 file
                checksum_content = file.stream.read().decode('utf-8', errors='ignore').strip()
                expected_hash = checksum_content.split()[0].lower() if checksum_content else None
                
                # The checksum filename is usually (data_file_name).sha1
                data_filename = file.filename[:-5] 
                checksum_files[data_filename] = expected_hash
            else:
                data_files[file.filename] = file.stream

        # Process the data files
        for filename, stream in data_files.items():
            # Use tempfile to save for hashing (if stream processing is complex, this is safer)
            with NamedTemporaryFile(delete=False) as temp_file:
                stream.seek(0)
                temp_file.write(stream.read())
                temp_path = temp_file.name

            # Compute hash (using path for simplicity with NamedTemporaryFile)
            # Re-open the file from the temp path to ensure consistency
            with open(temp_path, 'rb') as f:
                computed_hash = compute_sha1_hash(f)
            
            # Clean up temporary file
            os.remove(temp_path)

            expected_hash = checksum_files.get(filename)
            verified = 'N/A'
            if expected_hash and computed_hash:
                # Feature 3: File Integrity Checker
                verified = 'MATCH' if computed_hash == expected_hash else 'MISMATCH'

            results.append({
                'filename': filename,
                'computed_hash': computed_hash,
                'expected_hash': expected_hash or 'N/A',
                'verified': verified
            })

            # Save record to database
            record = HashRecord(user_id=current_user.id, filename=filename, computed_hash=computed_hash)
            db.session.add(record)
            db.session.commit()
            
        # Return results as JSON for the AJAX script to handle (Feature 2)
        return jsonify(results)
    
    return render_template('batch_upload.html')


# --- 6. New Route: Download Checksum File ---

@app.route('/download-checksum/<filename>/<computed_hash>')
@login_required
def download_checksum(filename, computed_hash):
    """Generates and serves a standard .sha1 checksum file."""
    
    # Standard checksum file format: hash *filename
    checksum_content = f"{computed_hash} *{filename}\n"
    
    # Create the name for the checksum file
    checksum_filename = f"{filename}.sha1"
    
    # Use a temporary file path to store the content
    temp_path = os.path.join(app.config['UPLOAD_FOLDER'], checksum_filename)
    
    # Write the content to the temporary file
    try:
        with open(temp_path, 'w', encoding='utf-8') as f:
            f.write(checksum_content)
        
        # Send the file for download
        response = send_file(
            temp_path,
            as_attachment=True,
            download_name=checksum_filename,
            mimetype='text/plain'
        )
        
        # Schedule temporary file deletion after response is sent
        @response.call_on_close
        def remove_file():
            if os.path.exists(temp_path):
                os.remove(temp_path)
        
        return response
        
    except Exception as e:
        flash(f"Error generating checksum file: {e}", "danger")
        return redirect(url_for('batch_upload'))


@app.route('/download-report', methods=['POST'])
@login_required
def download_report():
    # Feature 5 & 7: Downloadable Reports (TXT)
    results_json = request.form.get('results_data')
    
    try:
        results = json.loads(results_json)
    except (json.JSONDecodeError, TypeError):
        flash("No valid data to generate report.", "danger")
        # Redirect back to the batch page after flashing the error
        return redirect(url_for('batch_upload'))

    # Simple TXT Report Generation
    report_content = f"SecureHash Integrity Report for {current_user.username}\n"
    # FIX: Using datetime.now() to fix the 500 Internal Server Error
    report_content += "Generated: " + datetime.now().strftime('%Y-%m-%d %H:%M:%S') + "\n" 
    report_content += "=" * 70 + "\n"
    
    for r in results:
        # Standard .sha1 file format: hash *filename
        report_content += f"{r['computed_hash']} *{r['filename']}\n"
        if r.get('verified') and r['verified'] != 'N/A':
             report_content += f"Verification Status: {r['verified']}\n"
        report_content += "-" * 70 + "\n"
        
    temp_filename = f"securehash_report_{current_user.id}.txt"
    report_path = os.path.join(app.config['UPLOAD_FOLDER'], temp_filename)
    
    # Write report content to a temporary file
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(report_content)
    
    # Send the file for download
    response = send_file(report_path, as_attachment=True, download_name='securehash_batch_report.txt')
    
    # Schedule temporary file deletion after response is sent
    @response.call_on_close
    def remove_file():
        os.remove(report_path)
    
    return response

if __name__ == '__main__':
    app.run(debug=True)