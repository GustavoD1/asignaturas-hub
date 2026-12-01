from app.features.asignatura.repositories import AsignaturaRepository
from splent_framework.services.BaseService import BaseService


class AsignaturaService(BaseService):
    def __init__(self):
        super().__init__(AsignaturaRepository())
