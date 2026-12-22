from pydantic import BaseModel


class ModelOption(BaseModel):
    key: str
    name: str
