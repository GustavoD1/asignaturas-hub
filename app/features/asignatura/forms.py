from flask_wtf import FlaskForm
from wtforms import SubmitField


class AsignaturaForm(FlaskForm):
    submit = SubmitField('Save asignatura')
