from enum import Enum
from typing import override


class ReadFailure(Enum):
    INVALID_CONFIGURATION = "invalid tracker configuration"
    CREDENTIAL_MISSING = "host credential is missing"
    CREDENTIAL_EXPIRED = "host credential has expired"
    CREDENTIAL_STORE_UNAVAILABLE = "host credential store is unavailable"
    AUTHENTICATION_REFUSED = "tracker refused authentication"
    PERMISSION_DENIED = "tracker denied permission"
    RATE_LIMITED = "tracker rate limited the request"
    UNAVAILABLE = "issue or tracker unavailable or inaccessible"
    DELETED = "issue was deleted"
    IDENTITY_CONFLICT = "issue identity or repository changed"
    INVALID_RESPONSE = "tracker returned an invalid response"

    @override
    def __str__(self) -> str:
        return self.value
