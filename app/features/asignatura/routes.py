from flask import render_template
from app.features.asignatura import asignatura_bp


@asignatura_bp.route('/asignatura', methods=['GET'])
def index():
    return render_template('asignatura/index.html')
