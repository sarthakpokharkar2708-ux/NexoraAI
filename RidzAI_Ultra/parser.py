import os
import io
from werkzeug.utils import secure_filename
from docx import Document
from PyPDF2 import PdfReader

ALLOWED_EXTENSIONS = {'txt', 'pdf', 'docx', 'png', 'jpg', 'jpeg', 'gif', 'bmp'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def parse_txt(stream):
    try:
        return stream.read().decode('utf-8', errors='ignore')
    except Exception:
        return ''


def parse_docx(stream):
    file_stream = io.BytesIO(stream.read())
    document = Document(file_stream)
    return '\n'.join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())


def parse_pdf(stream):
    file_stream = io.BytesIO(stream.read())
    reader = PdfReader(file_stream)
    text = []
    for page in reader.pages:
        page_text = page.extract_text() or ''
        text.append(page_text)
    return '\n'.join(text)


def parse_uploaded_file(file):
    filename = secure_filename(file.filename)
    extension = filename.rsplit('.', 1)[1].lower()
    if extension == 'txt':
        return parse_txt(file.stream)
    if extension == 'docx':
        return parse_docx(file.stream)
    if extension == 'pdf':
        return parse_pdf(file.stream)
    if extension in {'png', 'jpg', 'jpeg', 'gif', 'bmp'}:
        return 'Image uploaded. Please describe the image or ask a question about it.'
    return ''
