from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from typing import ClassVar as _ClassVar, Optional as _Optional

DESCRIPTOR: _descriptor.FileDescriptor

class SubmitCalculationRequest(_message.Message):
    __slots__ = ("calculation_id", "operand_a", "operator", "operand_b")
    CALCULATION_ID_FIELD_NUMBER: _ClassVar[int]
    OPERAND_A_FIELD_NUMBER: _ClassVar[int]
    OPERATOR_FIELD_NUMBER: _ClassVar[int]
    OPERAND_B_FIELD_NUMBER: _ClassVar[int]
    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str
    def __init__(self, calculation_id: _Optional[str] = ..., operand_a: _Optional[str] = ..., operator: _Optional[str] = ..., operand_b: _Optional[str] = ...) -> None: ...

class SubmitCalculationResponse(_message.Message):
    __slots__ = ("calculation_id", "status")
    CALCULATION_ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    calculation_id: str
    status: str
    def __init__(self, calculation_id: _Optional[str] = ..., status: _Optional[str] = ...) -> None: ...
