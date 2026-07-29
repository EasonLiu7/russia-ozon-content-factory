import re
from uuid import UUID


_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


class InvalidGeneratedImageKey(ValueError):
    pass


def generated_image_object_key(
    *,
    organization_id: UUID,
    job_id: UUID,
    sha256_hex: str,
    output_format: str,
) -> str:
    if not isinstance(organization_id, UUID) or not isinstance(job_id, UUID):
        raise InvalidGeneratedImageKey("organization and job IDs must be UUIDs")
    if _SHA256_PATTERN.fullmatch(sha256_hex) is None:
        raise InvalidGeneratedImageKey("SHA-256 must be lowercase hexadecimal")
    if output_format != "png":
        raise InvalidGeneratedImageKey("only PNG output is currently supported")
    return (
        f"organizations/{organization_id}/generated/images/{job_id}/"
        f"{sha256_hex}.{output_format}"
    )
