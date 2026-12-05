from flask_wtf import FlaskForm
from flask_wtf.file import FileRequired, MultipleFileField
from wtforms import FieldList, FormField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import URL, DataRequired, Length, Optional

from app.features.dataset.forms import AuthorForm
from app.features.dataset.models import PublicationType


class AsignaturaForm(FlaskForm):
    title = StringField(
        "Título",
        validators=[DataRequired(), Length(max=120)],
    )
    desc = TextAreaField("Descripción", validators=[DataRequired()])
    publication_type = SelectField(
        "Tipo de publicación",
        choices=[
            (item.value, item.name.replace("_", " ").title())
            for item in PublicationType
        ],
        default=PublicationType.NONE.value,
        validators=[DataRequired()],
    )
    publication_doi = StringField(
        "URL del DOI de la publicación",
        validators=[Optional(), Length(max=120), URL()],
    )
    tags = StringField(
        "Etiquetas (separadas por comas)",
        validators=[Optional(), Length(max=120)],
    )
    authors = FieldList(FormField(AuthorForm))
    archivos = MultipleFileField(
        "Archivos JSON de asignaturas",
        validators=[FileRequired("Selecciona al menos un archivo JSON.")],
    )

    submit = SubmitField("Guardar en local")
    publish = SubmitField("Guardar y publicar en Zenodo")

    def get_dsmetadata(self):
        return {
            "title": self.title.data.strip(),
            "description": self.desc.data.strip(),
            "publication_type": PublicationType(self.publication_type.data),
            "publication_doi": self.publication_doi.data or None,
            "tags": self.tags.data or None,
        }

    def get_authors(self):
        return [author.get_author() for author in self.authors]

class AsignaturaEditForm(AsignaturaForm):
    authors = None
    archivos = MultipleFileField("Añadir archivos JSON")
    submit = SubmitField("Guardar cambios")
    publish = None