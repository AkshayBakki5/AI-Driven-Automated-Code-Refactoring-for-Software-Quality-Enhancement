from threading import Lock

from app.schemas import RefactorVerificationResponse


class UnknownVerificationError(LookupError):
    pass


class VerificationStore:
    def __init__(self) -> None:
        self._results: dict[str, RefactorVerificationResponse] = {}
        self._lock = Lock()

    def put(self, result: RefactorVerificationResponse) -> None:
        with self._lock:
            self._results[result.verification_id] = result

    def get(self, verification_id: str) -> RefactorVerificationResponse:
        with self._lock:
            result = self._results.get(verification_id)
        if result is None:
            raise UnknownVerificationError(
                f"Unknown verification_id: {verification_id}"
            )
        return result


verification_store = VerificationStore()
