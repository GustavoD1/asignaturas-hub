from splent_framework.repositories.BaseRepository import BaseRepository

from app.features.asignatura.models import Asignatura, AsignaturaDataset, AsignaturaFile


class AsignaturaRepository(BaseRepository):
    def __init__(self):
        super().__init__(AsignaturaDataset)


class AsignaturaItemRepository(BaseRepository):
    def __init__(self):
        super().__init__(Asignatura)


class AsignaturaFileRepository(BaseRepository):
    def __init__(self):
        super().__init__(AsignaturaFile)
