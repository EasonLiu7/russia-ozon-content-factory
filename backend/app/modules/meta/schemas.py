from pydantic import BaseModel


class BuildIdentity(BaseModel):
    git_sha: str
    version: str
    channel: str
