"""Tests unitarios de T02: utilidades de texto (`evaluador.texto`).

Son la base de CP-06, CP-16, CP-17 y CP-21; los tests completos de esos CP
están en las tareas que los usan (T03 y T07). Todos los datos son ficticios.
"""

from evaluador.texto import aparece, contiene_palabras, normalizar, normalizar_url

# --- normalizar ---------------------------------------------------------------


def test_normalizar_quita_tildes():
    assert normalizar("Gestión de configuración") == "gestion de configuracion"
    assert normalizar("pingüino ñandú") == "pinguino nandu"


def test_normalizar_pasa_a_minusculas():
    assert normalizar("PYTHON y Docker") == "python y docker"


def test_normalizar_deja_un_solo_espacio():
    assert normalizar("  tres   años\tde \n experiencia  ") == "tres anos de experiencia"


def test_cp06_empresa_con_tilde_igual_a_mayusculas():
    assert normalizar("Acmé") == normalizar("ACME")


# --- aparece ------------------------------------------------------------------


TEXTO_OFERTA = "Buscamos persona con  Experiencia en   Python y conocimientos de\nGestión de proyectos."


def test_aparece_cita_literal():
    assert aparece("Experiencia en   Python", TEXTO_OFERTA)


def test_cp21_cita_con_mayusculas_tildes_o_espacios_distintos():
    assert aparece("EXPERIENCIA EN PYTHON", TEXTO_OFERTA)
    assert aparece("gestion de proyectos", TEXTO_OFERTA)
    assert aparece("conocimientos   de gestión", TEXTO_OFERTA)


def test_aparece_cita_inexistente():
    assert not aparece("experiencia en Java", TEXTO_OFERTA)


def test_aparece_cita_vacia_o_de_espacios_nunca_cuenta():
    # Una cita vacía no es una cita literal (diseño §4.1, guardrail de D3).
    assert not aparece("", TEXTO_OFERTA)
    assert not aparece("   \t\n ", TEXTO_OFERTA)
    assert not aparece("", "")


# --- normalizar_url -----------------------------------------------------------


def test_normalizar_url_esquema_y_dominio_en_minusculas():
    assert normalizar_url("HTTPS://Empleo.Example.COM/Ofertas/123") == "https://empleo.example.com/Ofertas/123"


def test_normalizar_url_quita_fragmento():
    assert normalizar_url("https://example.com/oferta/7#descripcion") == "https://example.com/oferta/7"


def test_normalizar_url_quita_barra_final():
    assert normalizar_url("https://example.com/oferta/7/") == "https://example.com/oferta/7"


def test_normalizar_url_quita_refid():
    assert normalizar_url("https://example.com/jobs/view/123?refId=abc") == "https://example.com/jobs/view/123"


def test_normalizar_url_quita_parametros_de_seguimiento():
    for parametro in ("refId", "trackingId", "trk", "eBP", "currentJobId"):
        url = f"https://example.com/jobs/view/123?{parametro}=x1"
        assert normalizar_url(url) == "https://example.com/jobs/view/123", parametro


def test_normalizar_url_quita_utm():
    url = "https://example.com/oferta/9?utm_source=boletin&utm_medium=correo&utm_campaign=otono"
    assert normalizar_url(url) == "https://example.com/oferta/9"


def test_normalizar_url_conserva_gh_jid():
    url = "https://boards.example.com/empresa-ficticia/jobs?gh_jid=111&utm_source=web"
    assert normalizar_url(url) == "https://boards.example.com/empresa-ficticia/jobs?gh_jid=111"


def test_normalizar_url_conserva_otros_parametros_y_su_orden():
    url = "https://example.com/buscar?id=5&trk=abc&pagina=2"
    assert normalizar_url(url) == "https://example.com/buscar?id=5&pagina=2"


def test_cp16_misma_oferta_con_refid_y_trackingid_es_la_misma_url():
    a = normalizar_url("https://www.example.com/jobs/view/123/?refId=abc")
    b = normalizar_url("https://www.example.com/jobs/view/123?trackingId=xyz")
    assert a == b


def test_cp17_gh_jid_distinto_no_es_la_misma_url():
    a = normalizar_url("https://boards.example.com/empresa-ficticia/jobs?gh_jid=111")
    b = normalizar_url("https://boards.example.com/empresa-ficticia/jobs?gh_jid=222")
    assert a != b


# --- contiene_palabras (D24 y candidatos de la comparación) -------------------


def _palabras(texto: str, parte: str) -> bool:
    return contiene_palabras(normalizar(texto), normalizar(parte))


def test_contiene_palabras_java_no_esta_en_javascript():
    assert not _palabras("Experiencia con JavaScript", "Java")
    assert _palabras("Experiencia con Java y JavaScript", "Java")


def test_contiene_palabras_c_no_esta_en_cpp_ni_en_csharp():
    assert not _palabras("Experiencia con C++", "C")
    assert not _palabras("Experiencia con C#", "C")
    assert _palabras("Experiencia con C++", "C++")
    assert _palabras("Experiencia con C#", "C#")
    assert _palabras("Programación en C y Python", "C")


def test_contiene_palabras_net_no_esta_en_asp_net():
    assert not _palabras("Desarrollo con ASP.NET", ".NET")
    assert _palabras("Desarrollo con .NET Core", ".NET")


def test_contiene_palabras_go_no_esta_en_google():
    assert not _palabras("Despliegue en Google Cloud", "Go")
    assert not _palabras("Gestión de algoritmos", "Go")
    assert _palabras("Microservicios en Go", "Go")
    assert _palabras("Go/Rust", "Go")


def test_contiene_palabras_tildes_y_mayusculas():
    assert _palabras("NIVEL ALTO DE INGLES", "Inglés")
    assert _palabras("Gestión de PROYECTOS", "gestion de proyectos")


def test_contiene_palabras_puntuacion_final():
    assert _palabras("Se valora Docker.", "Docker")
    assert _palabras("Python, SQL; Git", "SQL")
    assert _palabras("(Linux)", "Linux")


def test_contiene_palabras_vacios():
    assert not contiene_palabras("", "python")
    assert not contiene_palabras("python", "")
