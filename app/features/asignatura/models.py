from app import db
from app.features.dataset.models import BaseDataset


class AsignaturaDataset(BaseDataset):
    """Dataset subtype containing academic subject data."""

    __tablename__ = "asignatura_dataset"

    id = db.Column(db.Integer, db.ForeignKey("data_set.id"), primary_key=True)
    asignaturas = db.relationship("Asignatura", backref="dataset", lazy=True, cascade="all, delete-orphan")
    asignatura_files = db.relationship("AsignaturaFile", backref="dataset", lazy=True, cascade="all, delete-orphan")

    __mapper_args__ = {"polymorphic_identity": "asignatura"}

    def files(self):
        return self.asignatura_files

    def __repr__(self):
        return f"AsignaturaDataset<{self.id}>"


class Asignatura(db.Model):
    """Academic subject belonging to an AsignaturaDataset."""

    __tablename__ = "asignatura"

    id = db.Column(db.Integer, primary_key=True)

    dataset_id = db.Column(db.Integer, db.ForeignKey("asignatura_dataset.id"), nullable=False)

    asignatura_file_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "asignatura_file.id",
            name="fk_asignatura_asignatura_file_id",
        ),
        nullable=False,
    )
    archivo = db.relationship("AsignaturaFile")

    __table_args__ = (
        db.UniqueConstraint(
            "asignatura_file_id",
            name="uq_asignatura_asignatura_file_id",
        ),
    )

    codigo = db.Column(db.String(7), nullable=False)
    nombre = db.Column(db.String(255), nullable=False)
    curso = db.Column(db.Integer, nullable=False)
    duracion = db.Column(db.String(50), nullable=False)
    creditos = db.Column(db.Float, nullable=False)
    tipo_formacion = db.Column(db.String(50), nullable=False)
    departamento = db.Column(db.String(255), nullable=False)
    profesores = db.Column(db.JSON, nullable=False)
    url_ficha = db.Column(
        db.Text, nullable=False
    )  # pongo .Text porque la longitud de las urls pueden ser muy largas y así no las limito

    def to_dict(self):
        return {
            "codigo": self.codigo,
            "nombre": self.nombre,
            "curso": self.curso,
            "duracion": self.duracion,
            "creditos": float(self.creditos),
            "tipo_formacion": self.tipo_formacion,
            "departamento": self.departamento,
            "profesores": self.profesores,
            "url_ficha": self.url_ficha,
        }

    def __repr__(self):
        return f"Asignatura<{self.codigo}>"


class AsignaturaFile(db.Model):
    """JSON file belonging to an AsignaturaDataset."""

    __tablename__ = "asignatura_file"

    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("asignatura_dataset.id"), nullable=False)

    name = db.Column(db.String(120), nullable=False)
    checksum = db.Column(db.String(120), nullable=False)
    size = db.Column(db.Integer, nullable=False)

    def __repr__(self):
        return f"AsignaturaFile<{self.name}>"
