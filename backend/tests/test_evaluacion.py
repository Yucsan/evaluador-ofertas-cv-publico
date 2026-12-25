"""Tests de T08: métricas de la extracción (RF-17, diseño §6).

RF-17 no tiene CP en `requisitos.md`; los tests se nombran `test_rf17_...`.
Los valores esperados están calculados a mano a partir de
`datos/metricas/ofertas.txt` y `datos/metricas/anotaciones.yaml`, que son
ficticios (empresas inventadas y dominios de ejemplo). Ningún test llama a Ollama.

Cálculo a mano del conjunto de `datos/metricas/` (respuestas de `respuestas_conjunto()`):

- Oferta 1 (4 anotados). El LLM devuelve 5 citas; una no aparece en el texto y el
  guardrail la rechaza, así que quedan 4 extraídas. Pares: «3 AÑOS…» (igual
  normalizada), «Django» (contenida en la anotada), «Inglés nivel B2.» (contiene
  a la anotada). «Carné de conducir B» sobra; «Experiencia con Docker» no se extrae.
  P = 3/4, C = 3/4, F1 = 0,75. Tipo 3/3; categoría 2/3 («Inglés» como `otro`).
  Puesto acertado.
- Oferta 2 (3 anotados). 2 extraídas, las dos con cita idéntica. P = 2/2, C = 2/3,
  F1 = 2·1·(2/3)/(1 + 2/3) = 0,8. Tipo 1/2 (PL-300 como obligatorio); categoría 2/2.
  Puesto equivocado (devuelve la empresa, que sí aparece en el texto).
- Oferta 3: sin anotar. Se excluye y no se llama al LLM.
- Oferta 4 (2 anotados): Ollama falla, queda no evaluada. P = —, C = 0/2, F1 = —.
  El puesto anotado cuenta como no acertado.

Totales (micro): 9 anotados, 6 extraídos, 5 emparejados.
P = 5/6, C = 5/9, F1 = 2·5/(6 + 9) = 2/3. Tipo 4/5; categoría 4/5; puesto 1/3.
Citas rechazadas 1/7 (1 rechazada de 6 + 1 devueltas). No evaluadas 1/3.
Tiempos con el reloj falso: 10 s, 30 s y 0,5 s → medio 13,5 s.
"""

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest
from evaluador import prompts
from evaluador.config import Config
from evaluador.evaluacion import (
    cargar_anotaciones,
    emparejar,
    esta_anotada,
    evaluar_extraccion,
    formatear_markdown,
    metricas_oferta,
)
from evaluador.llm import ErrorOllama, LLMFalso
from evaluador.modelos import (
    InformeMetricas,
    OfertaAnotada,
    OfertaExtraida,
    OfertaSeparada,
    RequisitoAnotado,
    RequisitoLLM,
)
from evaluador.prompts import VERSION_EXTRACCION

DATOS = Path(__file__).parent / "datos" / "metricas"
RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "backend" / "scripts" / "evaluar_extraccion.py"
AHORA = datetime(2026, 12, 13, 10, 30, 0)


# --- Utilidades ----------------------------------------------------------------------


def anotado(cita: str, tipo: str = "obligatorio", categoria: str = "tecnologia") -> RequisitoAnotado:
    return RequisitoAnotado(cita=cita, tipo=tipo, categoria=categoria)


def extraido(cita: str, tipo: str = "obligatorio", categoria: str = "tecnologia") -> RequisitoLLM:
    return RequisitoLLM(cita=cita, tipo=tipo, categoria=categoria)


def respuesta(puesto: str, *requisitos: tuple[str, str, str]) -> str:
    datos = {"puesto": puesto, "requisitos": [{"cita": c, "tipo": t, "categoria": k} for c, t, k in requisitos]}
    return json.dumps(datos, ensure_ascii=False)


def respuestas_conjunto() -> list:
    """Respuestas del LLM falso para las ofertas anotadas 1, 2 y 4, en ese orden."""
    return [
        respuesta(
            "Desarrollador/a Python",
            ("3 AÑOS de experiencia con Python", "obligatorio", "experiencia"),
            ("Django", "obligatorio", "tecnologia"),
            ("Inglés nivel B2.", "obligatorio", "otro"),
            ("Carné de conducir B", "deseable", "otro"),
            ("Experiencia con Kubernetes", "obligatorio", "tecnologia"),  # no está en el texto
        ),
        respuesta(
            "Cardelia Consultores",
            ("dominio de SQL", "obligatorio", "tecnologia"),
            ("certificación PL-300", "obligatorio", "certificacion"),
        ),
        ErrorOllama("tiempo agotado: el modelo 'falso' no respondió en 300 s."),
    ]


def reloj_falso(*marcas: float):
    """Reloj que devuelve las marcas en orden (inicio y fin de cada oferta)."""
    pendientes = list(marcas)
    return lambda: pendientes.pop(0)


def evaluar_conjunto(llm: LLMFalso | None = None) -> InformeMetricas:
    anotaciones, separacion = cargar_anotaciones(DATOS / "anotaciones.yaml")
    return evaluar_extraccion(
        anotaciones,
        separacion,
        llm or LLMFalso(respuestas_conjunto(), nombre="modelo-falso:1b"),
        Config(),
        reloj=reloj_falso(0, 10, 100, 130, 200, 200.5),
        ahora=AHORA,
    )


def oferta_extraida(texto: str, puesto: str, requisitos: list[RequisitoLLM], **extra) -> OfertaExtraida:
    oferta = OfertaSeparada(numero=1, empresa="Empresa Inventada", url=None, texto=texto)
    estado = extra.pop("estado", "extraida")
    return OfertaExtraida(
        oferta=oferta, estado=estado, puesto=puesto, requisitos=requisitos, modelo="falso", intentos=1, **extra
    )


# --- Emparejamiento --------------------------------------------------------------------


def test_rf17_emparejamiento_primero_iguales_y_despues_contencion():
    anotados = [anotado("Python"), anotado("Python y Django")]
    extraidos = [extraido("python y  DJANGO"), extraido("Python")]
    # Si se emparejara en una sola pasada, "Python" se quedaría con "python y DJANGO" por contención.
    assert emparejar(anotados, extraidos) == [(0, 1), (1, 0)]


def test_rf17_emparejamiento_contencion_en_los_dos_sentidos_y_tildes():
    anotados = [anotado("Conocimientos de Django y PostgreSQL"), anotado("Inglés nivel B2")]
    extraidos = [extraido("ingles nivel b2."), extraido("Django")]
    assert emparejar(anotados, extraidos) == [(0, 1), (1, 0)]


def test_rf17_cada_extraido_se_usa_una_sola_vez():
    anotados = [anotado("Python"), anotado("Python avanzado")]
    extraidos = [extraido("Python")]
    assert emparejar(anotados, extraidos) == [(0, 0)]


def test_rf17_contencion_por_palabras_completas():
    # Una subcadena que no es palabra completa no empareja.
    assert emparejar([anotado("Java")], [extraido("Experiencia con JavaScript")]) == []
    assert emparejar([anotado("C")], [extraido("Conocimientos de Java")]) == []
    assert emparejar([anotado("Go")], [extraido("Experiencia con Google Cloud")]) == []
    # Una palabra completa sí, en los dos sentidos.
    assert emparejar([anotado("Python")], [extraido("3 años de experiencia con Python")]) == [(0, 0)]
    assert emparejar([anotado("3 años de experiencia con Python")], [extraido("python")]) == [(0, 0)]
    # La puntuación de alrededor separa palabras: «B2» y «B2.» emparejan.
    assert emparejar([anotado("Inglés nivel B2")], [extraido("Inglés nivel B2.")]) == [(0, 0)]


def test_rf17_contencion_con_signos_de_tecnologias():
    # «+» y «#» cuentan como parte de la palabra: C no es C++ ni C#.
    assert emparejar([anotado("C")], [extraido("Experiencia con C++")]) == []
    assert emparejar([anotado("C")], [extraido("Dominio de C#")]) == []
    assert emparejar([anotado("C++")], [extraido("Experiencia con C++ y Rust")]) == [(0, 0)]
    assert emparejar([anotado("C#")], [extraido("Dominio de C#, .NET y SQL Server")]) == [(0, 0)]
    assert emparejar([anotado(".NET")], [extraido("Dominio de C#, .NET y SQL Server")]) == [(0, 0)]
    assert emparejar([anotado("Node.js")], [extraido("Experiencia con Node.js y React")]) == [(0, 0)]
    # El punto no es parte de la palabra: «.NET» no está dentro de «ASP.NET» (va pegado a «asp»).
    assert emparejar([anotado(".NET")], [extraido("Experiencia con ASP.NET")]) == []


def test_rf17_version_del_prompt_es_la_que_usa_la_extraccion():
    from evaluador import extraccion

    assert getattr(prompts, VERSION_EXTRACCION) is prompts.PROMPT_EXTRACCION is extraccion.PROMPT_EXTRACCION


def test_rf17_sin_coincidencias_no_hay_pares():
    assert emparejar([anotado("Java")], [extraido("Kotlin")]) == []
    assert emparejar([], [extraido("Kotlin")]) == []
    assert emparejar([anotado("Java")], []) == []


# --- Métricas por oferta, calculadas a mano ---------------------------------------------------


def test_rf17_metricas_de_una_oferta_calculadas_a_mano():
    anotada = OfertaAnotada(
        numero=1,
        empresa="Empresa Inventada",
        puesto="Técnico de Redes",
        requisitos=[
            anotado("Cisco", categoria="tecnologia"),
            anotado("Inglés B2", categoria="idioma"),
            anotado("CCNA", "deseable", "certificacion"),
            anotado("Carné B", "deseable", "otro"),
            anotado("2 años de experiencia", categoria="experiencia"),
        ],
    )
    texto = "Técnico de Redes. Cisco, Inglés B2, CCNA, Carné B, Linux, Windows, 2 años de experiencia."
    extraida = oferta_extraida(
        texto,
        "TECNICO de redes",
        [
            extraido("Cisco"),  # par: tipo y categoría bien
            extraido("Inglés B2", categoria="otro"),  # par: categoría mal
            extraido("CCNA", "obligatorio", "certificacion"),  # par: tipo mal
            extraido("Linux"),  # sobra
            extraido("Windows"),  # sobra
            extraido("Carné B", "obligatorio", "idioma"),  # par: tipo y categoría mal
        ],
    )
    m = metricas_oferta(anotada, extraida, segundos=12.5)
    assert (m.anotados, m.extraidos, m.emparejados) == (5, 6, 4)
    assert m.precision == pytest.approx(4 / 6)
    assert m.cobertura == pytest.approx(4 / 5)
    # F1 = 2·(2/3)·(4/5) / (2/3 + 4/5) = (16/15) / (22/15) = 8/11
    assert m.f1 == pytest.approx(8 / 11)
    assert (m.aciertos_tipo, m.aciertos_categoria) == (2, 2)
    assert m.acierto_tipo == pytest.approx(0.5)
    assert m.acierto_categoria == pytest.approx(0.5)
    assert m.puesto_acertado is True  # se compara con normalizar
    assert m.segundos == 12.5
    assert m.no_extraidas == ["2 años de experiencia"]
    assert m.sobrantes == ["Linux", "Windows"]


def test_rf17_division_por_cero_da_none_sin_excepciones():
    texto = "Puesto de prueba con Python."
    # 0 extraídos: precisión y F1 sin definir; cobertura 0.
    vacia = oferta_extraida(texto, "", [])
    m = metricas_oferta(OfertaAnotada(numero=1, empresa="E", puesto="", requisitos=[anotado("Python")]), vacia, 1)
    assert (m.precision, m.cobertura, m.f1) == (None, 0.0, None)
    assert (m.acierto_tipo, m.acierto_categoria) == (None, None)  # sin pares
    assert m.puesto_acertado is None  # puesto anotado vacío: no cuenta

    # 0 anotados (oferta anotada solo con el puesto): cobertura y F1 sin definir; precisión 0.
    con_uno = oferta_extraida(texto, "Puesto de prueba", [extraido("Python")])
    m = metricas_oferta(OfertaAnotada(numero=1, empresa="E", puesto="Puesto de prueba", requisitos=[]), con_uno, 1)
    assert (m.precision, m.cobertura, m.f1) == (0.0, None, None)
    assert m.puesto_acertado is True

    # Precisión y cobertura 0: F1 = 0, no división por cero.
    m = metricas_oferta(
        OfertaAnotada(numero=1, empresa="E", puesto="", requisitos=[anotado("Java")]),
        oferta_extraida(texto, "", [extraido("Python")]),
        1,
    )
    assert (m.precision, m.cobertura, m.f1) == (0.0, 0.0, 0.0)


def test_rf17_oferta_anotada_si_tiene_puesto_o_requisitos():
    assert not esta_anotada(OfertaAnotada(numero=1, empresa="E", puesto="", requisitos=[]))
    assert not esta_anotada(OfertaAnotada(numero=1, empresa="E", puesto="   ", requisitos=[]))
    assert esta_anotada(OfertaAnotada(numero=1, empresa="E", puesto="Analista", requisitos=[]))
    assert esta_anotada(OfertaAnotada(numero=1, empresa="E", puesto="", requisitos=[anotado("SQL")]))


# --- Conjunto completo (datos/metricas), calculado a mano --------------------------------------


def test_rf17_totales_calculados_a_mano():
    informe = evaluar_conjunto()
    t = informe.totales
    assert (t.ofertas_evaluadas, t.ofertas_sin_anotar, t.ofertas_no_evaluadas) == (3, 1, 1)
    assert (t.anotados, t.extraidos, t.emparejados) == (9, 6, 5)
    assert t.precision == pytest.approx(5 / 6)
    assert t.cobertura == pytest.approx(5 / 9)
    assert t.f1 == pytest.approx(2 / 3)
    assert t.acierto_tipo == pytest.approx(4 / 5)
    assert t.acierto_categoria == pytest.approx(4 / 5)
    assert (t.puestos_anotados, t.puestos_acertados) == (3, 1)
    assert t.acierto_puesto == pytest.approx(1 / 3)
    assert (t.citas_devueltas, t.citas_rechazadas) == (7, 1)
    assert t.proporcion_citas_rechazadas == pytest.approx(1 / 7)
    assert t.proporcion_no_evaluadas == pytest.approx(1 / 3)
    assert t.tiempo_total == pytest.approx(40.5)
    assert t.tiempo_medio == pytest.approx(13.5)
    # Solo las extraídas (1 y 2): (10 + 30) / 2.
    assert t.tiempo_medio_extraidas == pytest.approx(20.0)


def test_rf17_metricas_por_oferta_del_conjunto():
    informe = evaluar_conjunto()
    assert [m.numero for m in informe.ofertas] == [1, 2, 4]
    uno, dos, cuatro = informe.ofertas

    assert (uno.precision, uno.cobertura, uno.f1) == pytest.approx((0.75, 0.75, 0.75))
    assert (uno.aciertos_tipo, uno.aciertos_categoria, uno.citas_rechazadas) == (3, 2, 1)
    assert uno.puesto_acertado is True
    assert uno.sobrantes == ["Carné de conducir B"]
    assert uno.no_extraidas == ["Experiencia con Docker"]
    assert len(uno.avisos_rechazo) == 1 and "Kubernetes" in uno.avisos_rechazo[0]

    assert (dos.precision, dos.cobertura, dos.f1) == pytest.approx((1.0, 2 / 3, 0.8))
    assert (dos.aciertos_tipo, dos.aciertos_categoria) == (1, 2)
    assert dos.puesto_acertado is False

    assert cuatro.estado == "no_evaluada" and "error del LLM" in cuatro.motivo
    assert (cuatro.precision, cuatro.cobertura, cuatro.f1) == (None, 0.0, None)
    assert (cuatro.anotados, cuatro.extraidos) == (2, 0)
    assert cuatro.puesto_acertado is False
    assert [m.segundos for m in informe.ofertas] == pytest.approx([10, 30, 0.5])


def test_rf17_ofertas_sin_anotar_no_se_extraen():
    llm = LLMFalso(respuestas_conjunto(), nombre="modelo-falso:1b")
    evaluar_conjunto(llm)
    assert llm.llamadas == 3
    assert all("Orvalle" not in usuario for _, usuario, _ in llm.peticiones)


def test_rf17_progreso_por_oferta():
    anotaciones, separacion = cargar_anotaciones(DATOS / "anotaciones.yaml")
    eventos = []
    evaluar_extraccion(
        anotaciones,
        separacion,
        LLMFalso(respuestas_conjunto()),
        Config(),
        reloj=reloj_falso(0, 1, 2, 3, 4, 5),
        progreso=lambda i, n, oferta, m: eventos.append((i, n, oferta.numero, m is not None)),
        ahora=AHORA,
    )
    # Un aviso al empezar cada oferta (sin métricas) y otro al terminarla (con métricas).
    assert eventos == [(1, 3, 1, False), (1, 3, 1, True), (2, 3, 2, False), (2, 3, 2, True),
                       (3, 3, 4, False), (3, 3, 4, True)]  # fmt: skip


def test_rf17_cabecera_con_fecha_modelo_y_prompt():
    informe = evaluar_conjunto()
    assert informe.modelo == "modelo-falso:1b"
    assert informe.prompt == VERSION_EXTRACCION == "EXTRACCION_V4"
    assert informe.fecha == "2026-12-13T10:30:00"
    # El JSON se puede volver a leer con el mismo modelo.
    assert InformeMetricas.model_validate_json(informe.model_dump_json()) == informe


def test_rf17_sin_ofertas_anotadas_todo_sin_definir():
    anotaciones, separacion = cargar_anotaciones(DATOS / "anotaciones.yaml")
    for oferta in anotaciones.ofertas:
        oferta.puesto, oferta.requisitos = "", []
    llm = LLMFalso([])
    informe = evaluar_extraccion(anotaciones, separacion, llm, Config(), reloj=reloj_falso(), ahora=AHORA)
    t = informe.totales
    assert llm.llamadas == 0
    assert (t.ofertas_evaluadas, t.ofertas_sin_anotar) == (0, 4)
    assert (t.precision, t.cobertura, t.f1, t.acierto_puesto) == (None, None, None, None)
    assert (t.proporcion_no_evaluadas, t.proporcion_citas_rechazadas, t.tiempo_medio) == (None, None, None)
    assert t.tiempo_medio_extraidas is None
    assert "—" in formatear_markdown(informe)


# --- Markdown --------------------------------------------------------------------------


def test_rf17_markdown_con_cifras_y_sin_textos_de_ofertas():
    md = formatear_markdown(evaluar_conjunto())
    assert "modelo-falso:1b" in md and "EXTRACCION_V4" in md and "2026-12-13 10:30:00" in md
    assert "| Precisión | 83,3 % (5/6) |" in md
    assert "| Cobertura | 55,6 % (5/9) |" in md
    assert "| F1 | 66,7 % |" in md
    assert "| Acierto del puesto | 33,3 % (1/3) |" in md
    assert "| Citas rechazadas | 14,3 % (1/7) |" in md
    assert "| Ofertas no evaluadas | 33,3 % (1/3) |" in md
    assert "| Tiempo medio por oferta | 13,5 s |" in md
    assert "| Tiempo medio por oferta extraída | 20,0 s |" in md
    assert "sin anotar" in md
    # Solo cifras: ni empresas, ni puestos, ni citas, ni motivos con texto de la oferta.
    for texto in ("Brezomar", "Cardelia", "Tesmira", "Orvalle", "Django", "Kubernetes", "Analista", "Carné"):
        assert texto not in md


# --- Script evaluar_extraccion.py ---------------------------------------------------------


def _cargar_script():
    spec = importlib.util.spec_from_file_location("evaluar_extraccion", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _fabrica(llamadas: list):
    """Sustituye a Ollama: registra el modelo y la URL pedidos y devuelve un LLMFalso."""

    def crear(modelo: str, url: str, config: Config) -> LLMFalso:
        llamadas.append((modelo, url))
        return LLMFalso(respuestas_conjunto(), nombre=modelo)

    return crear


def test_rf17_script_escribe_json_y_markdown(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    script = _cargar_script()
    pedidas: list = []
    salida = tmp_path / "metricas"
    codigo = script.main(
        [str(DATOS / "anotaciones.yaml"), "--salida", str(salida), "--modelo", "modelo-falso:1b"],
        crear_llm=_fabrica(pedidas),
        reloj=reloj_falso(0, 10, 100, 130, 200, 200.5),
        ahora=lambda: AHORA,
    )
    assert codigo == 0, capsys.readouterr().err
    assert pedidas == [("modelo-falso:1b", "http://localhost:11434")]

    base = "metricas_20261213_103000_modelo-falso-1b_EXTRACCION_V4"
    assert sorted(p.name for p in salida.iterdir()) == [f"{base}.json", f"{base}.md"]
    informe = InformeMetricas.model_validate_json((salida / f"{base}.json").read_text(encoding="utf-8"))
    assert informe.totales.f1 == pytest.approx(2 / 3)
    assert "| Precisión | 83,3 % (5/6) |" in (salida / f"{base}.md").read_text(encoding="utf-8")

    out = capsys.readouterr().out
    assert "[1/3]" in out and "[3/3]" in out and "no evaluada" in out
    assert "1 sin anotar" in out


def test_rf17_script_no_sobrescribe_sin_forzar(tmp_path, capsys):
    script = _cargar_script()
    argumentos = [str(DATOS / "anotaciones.yaml"), "--salida", str(tmp_path)]

    def ejecutar(*extra: str) -> int:
        return script.main([*argumentos, *extra], crear_llm=_fabrica([]), reloj=lambda: 0.0, ahora=lambda: AHORA)

    assert ejecutar() == 0
    capsys.readouterr()
    assert ejecutar() == 1
    assert "ya existe" in capsys.readouterr().err
    assert ejecutar("--forzar") == 0


def test_rf17_script_ollama_no_disponible(tmp_path, capsys):
    script = _cargar_script()

    def sin_ollama(modelo: str, url: str, config: Config):
        raise ErrorOllama(f"Ollama no responde en {url}.")

    codigo = script.main(
        [str(DATOS / "anotaciones.yaml"), "--salida", str(tmp_path / "s"), "--ollama-url", "http://otra:1234"],
        crear_llm=sin_ollama,
    )
    assert codigo == 1
    assert "Ollama no responde en http://otra:1234" in capsys.readouterr().err
    assert not (tmp_path / "s").exists()


def test_rf17_script_anotaciones_no_validas(tmp_path, capsys):
    script = _cargar_script()
    mala = RAIZ / "backend" / "tests" / "datos" / "anotaciones" / "cita_inexistente.yaml"
    codigo = script.main([str(mala), "--salida", str(tmp_path)], crear_llm=_fabrica([]))
    assert codigo == 1
    assert "2 errores" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_rf17_script_comprueba_la_salida_antes_de_extraer(tmp_path, capsys):
    # Si los archivos ya existen, se avisa sin extraer nada (la extracción real tarda minutos).
    script = _cargar_script()
    base = "metricas_20261213_103000_modelo-falso-1b_EXTRACCION_V4"
    (tmp_path / f"{base}.md").write_text("previo", encoding="utf-8")
    creados: list = []
    llm = LLMFalso([], nombre="modelo-falso:1b")

    def crear(modelo: str, url: str, config: Config) -> LLMFalso:
        creados.append(modelo)
        return llm

    argumentos = [str(DATOS / "anotaciones.yaml"), "--salida", str(tmp_path), "--modelo", "modelo-falso:1b"]
    assert script.main(argumentos, crear_llm=crear, ahora=lambda: AHORA) == 1
    assert "ya existe" in capsys.readouterr().err
    assert llm.llamadas == 0
    assert (tmp_path / f"{base}.md").read_text(encoding="utf-8") == "previo"


def test_rf17_script_salida_no_escribible(tmp_path, capsys):
    # --salida apunta a un archivo, no a una carpeta: error antes de extraer.
    script = _cargar_script()
    archivo = tmp_path / "no_es_carpeta.txt"
    archivo.write_text("x", encoding="utf-8")
    llm = LLMFalso([])
    codigo = script.main(
        [str(DATOS / "anotaciones.yaml"), "--salida", str(archivo / "sub")],
        crear_llm=lambda m, u, c: llm,
        ahora=lambda: AHORA,
    )
    assert codigo == 1
    assert "no se puede escribir" in capsys.readouterr().err
    assert llm.llamadas == 0


def test_rf17_script_se_niega_a_escribir_dentro_del_repo(capsys):
    # El JSON lleva citas y empresas reales: tiene que ir al repo privado, nunca a este.
    script = _cargar_script()
    dentro = RAIZ / "resultados_que_no_deben_existir" / "metricas"
    creados: list = []
    codigo = script.main(
        [str(DATOS / "anotaciones.yaml"), "--salida", str(dentro)], crear_llm=_fabrica(creados), ahora=lambda: AHORA
    )
    assert codigo == 1
    assert "dentro del repositorio" in capsys.readouterr().err
    assert creados == []  # ni siquiera se contacta con Ollama
    assert not (RAIZ / "resultados_que_no_deben_existir").exists()


def test_rf17_script_detecta_la_raiz_del_repo(tmp_path):
    script = _cargar_script()
    assert script.RAIZ_REPO == RAIZ
    assert script.dentro_del_repo(RAIZ / "data" / "x", RAIZ)
    assert script.dentro_del_repo(RAIZ, RAIZ)
    assert not script.dentro_del_repo(tmp_path, RAIZ)


def test_rf17_script_precedencia_de_modelo(tmp_path, monkeypatch):
    # --modelo > OLLAMA_MODEL > TOML > defecto (D22); la URL, de OLLAMA_URL si no hay --ollama-url.
    script = _cargar_script()
    toml = tmp_path / "config.toml"
    toml.write_text('modelo = "del-toml"\n', encoding="utf-8")
    monkeypatch.setenv("OLLAMA_URL", "http://entorno:1")
    argumentos = [str(DATOS / "anotaciones.yaml"), "--config", str(toml), "--forzar"]

    pedidas: list = []
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    script.main([*argumentos, "--salida", str(tmp_path / "a")], crear_llm=_fabrica(pedidas), ahora=lambda: AHORA)
    monkeypatch.setenv("OLLAMA_MODEL", "del-entorno")
    script.main([*argumentos, "--salida", str(tmp_path / "b")], crear_llm=_fabrica(pedidas), ahora=lambda: AHORA)
    assert pedidas == [("del-toml", "http://entorno:1"), ("del-entorno", "http://entorno:1")]
