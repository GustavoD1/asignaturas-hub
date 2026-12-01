from app.features.asignatura.models import AsignaturaDataset, Asignatura, AsignaturaFile
from splent_framework.repositories.BaseRepository import BaseRepository


class AsignaturaRepository(BaseRepository):
    def __init__(self):
        super().__init__(AsignaturaDataset)


class AsignaturaItemRepository(BaseRepository):
    def __init__(self):
        super().__init__(Asignatura)

class AsignaturaFileRepository(BaseRepository):
    def __init__(self):
        super().__init__(AsignaturaFile)
