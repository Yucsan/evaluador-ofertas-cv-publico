"""Constructores de datos ficticios para los tests de la fase 2 (ofertas evaluadas, ejecuciones y perfiles)."""

from evaluador.modelos import (
    Aviso,
    ConfigUsada,
    Ejecucion,
    OfertaComparada,
    OfertaEvaluada,
    OfertaExtraida,
    OfertaSeparada,
    Perfil,
    RequisitoComparado,
    RequisitoLLM,
    Separacion,
)

CONFIG = ConfigUsada(
    umbral_verde=70,
    umbral_ambar=40,
    valor_parcial=0.5,
    max_huecos_verde=1,
    categorias_eliminatorias=["idioma"],
)


def perfil_basico() -> Perfil:
    """Perfil ficticio con Python y Java."""
    return Perfil.model_validate(
        {
            "contacto": {"nombre": "Marta Ejemplo Quiroga"},
            "tecnologias": [
                {"id": "python", "nombre": "Python", "evidencia": "Proyectos ficticios", "nivel": "avanzado"},
                {"id": "java", "nombre": "Java", "evidencia": "Prácticas ficticias", "nivel": "intermedio"},
            ],
        }
    )


def req(cita: str, estado: str = "cumple", ids: list[str] | None = None, tipo: str = "obligatorio"):
    """Requisito comparado. Un `cumple` o `parcial` sin `ids` explícitos usa `python`."""
    if ids is None:
        ids = [] if estado == "hueco" else ["python"]
    return RequisitoComparado(
        requisito=RequisitoLLM(cita=cita, tipo=tipo, categoria="tecnologia"),
        estado=estado,
        ids=ids,
        justificacion="Justificación ficticia.",
    )


def evaluada(
    numero: int,
    empresa: str,
    color: str,
    puntuacion: int | None,
    url: str | None = None,
    texto: str | None = None,
    requisitos: list[RequisitoComparado] | None = None,
    puesto: str = "Desarrollador",
    avisos: list[Aviso] | None = None,
    modo: str = "codigo",
) -> OfertaEvaluada:
    """Una oferta evaluada ficticia."""
    oferta = OfertaSeparada(
        numero=numero,
        empresa=empresa,
        url=url,
        texto=texto if texto is not None else f"Oferta de {empresa}. Se pide Python y Java.",
    )
    extraida = OfertaExtraida(
        oferta=oferta,
        estado="extraida",
        puesto=puesto,
        requisitos=[],
        avisos=avisos or [],
        modelo="modelo-falso",
        intentos=1,
    )
    comparada = OfertaComparada(
        extraida=extraida,
        estado="comparada",
        requisitos=requisitos if requisitos is not None else [req("Python")],
        modo=modo,
    )
    return OfertaEvaluada(comparada=comparada, color=color, puntuacion=puntuacion)


def ejecucion(ofertas: list[OfertaEvaluada], perfil: str = "perfil_a.yaml", modo: str = "codigo") -> Ejecucion:
    """Una ejecución de `evaluar` ficticia con esas ofertas."""
    return Ejecucion(
        fecha="2026-12-14T10:00:00",
        modelo="modelo-falso",
        modo_comparacion=modo,
        perfil=perfil,
        config=CONFIG,
        separacion=Separacion(ofertas=[o.comparada.extraida.oferta for o in ofertas]),
        ofertas=ofertas,
    )


def ejecucion_cp70() -> Ejecucion:
    """2 verdes, 1 ámbar, 1 roja y 1 gris, en un orden que no es el de procesado."""
    ofertas = [
        evaluada(1, "Roja SL", "rojo", 20, url="https://roja.example/1", requisitos=[req("Go", "hueco")]),
        evaluada(2, "Ambar SA", "ambar", 55, url="https://ambar.example/2"),
        evaluada(3, "Verde Baja SL", "verde", 75, url="https://verde-baja.example/3"),
        evaluada(4, "Gris SL", "gris", None, url="https://gris.example/4", requisitos=[]),
        evaluada(5, "Verde Alta SA", "verde", 95, url="https://verde-alta.example/5"),
    ]
    return ejecucion(ofertas)
