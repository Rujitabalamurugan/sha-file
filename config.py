# SecureHash_Integrity_Tool/config.py
import os

# Get the absolute path to the directory containing config.py (the project root)
basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'your_default_secure_secret_key_change_me'

    # *** CHANGE THIS LINE ***
    # Forces the use of the full system path to the database file
    SQLALCHEMY_DATABASE_URI = 'sqlite:///' + os.path.join(basedir, 'instance', 'securehash.db')

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_FOLDER = 'temp_uploads'
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024