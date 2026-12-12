"""Shared OpenAPI response declarations for the owner API."""

from app.schemas import ErrorResponse

_TEXT = {
    401: "Нет или неверный JWT владельца",
    404: "Объект не найден или принадлежит другому владельцу",
    405: "Метод не поддерживается",
    409: "Конфликт состояния",
    422: "Ошибка валидации",
    500: "Внутренняя ошибка, состояние базы не изменено",
}


def owner_errors(*codes: int) -> dict:
    return {code: {"model": ErrorResponse, "description": _TEXT[code]} for code in codes}
