"""One exception for everything a user can cause: it names the element and the field."""
from qe_core import Diagnostic


class CircuitError(ValueError):
    def __init__(self, code, message, element="$", field="$", kind="elements"):
        super().__init__(message)
        self.code, self.message, self.element, self.field, self.kind = code, message, element, field, kind

    def diagnostic(self):
        return Diagnostic(self.code, self.message, {"element_type": self.kind, "element_id": self.element, "field": self.field})
