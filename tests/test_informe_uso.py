# -*- coding: utf-8 -*-
"""informe_uso.py por el semáforo (Leo, 2/12/2026: «ajustá esto»). El cron nace sin las variables del servicio: el informe las
carga del env del bot y sale por la misma puerta que alert_admin_sync (registro_tg_bot.puerta_post). Sin red: requests.post de
mentira; el harness es la copia de HARNESS_DIR_PRUEBA_SILENCIO (si no está, se saltean). Tokens e ids de prueba: repo público."""
import os
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ_BOT, "tests"))
sys.path.insert(0, RAIZ_BOT)
import informe_uso as I  # noqa: E402
from test_silencio_bot import ADMIN, TOKEN, harness  # noqa: E402,F401  (la misma copia del harness y el mismo armado)

URL = "https://api.telegram.org/bot%s/sendMessage" % TOKEN
BANDERAS = {"GUARDIA": "1", "JEFE_SILENCIO": "1", "SILENCIO_ROJO": "1"}


def _env_del_bot(monkeypatch, **cambios):
    """Lo que leería informe_uso.env() del env del bot, con el entorno del proceso SIN esas variables (como el cron). Al terminar,
    monkeypatch deja el entorno como estaba (por eso cada nombre pasa antes por setenv)."""
    e = dict(BANDERAS, TELEGRAM_TOKEN=TOKEN, ADMIN_CHAT_ID=str(ADMIN))
    e.update(cambios)
    for k in e:
        monkeypatch.setenv(k, "x")
        monkeypatch.delenv(k)
    monkeypatch.setattr(I, "env", lambda: dict(e))
    monkeypatch.setattr(I, "armar", lambda: "📊 <b>Uso del bot de contenido</b> — 03/11 a 02/12 (40 interacciones)\n\n/rutina — 12")
    monkeypatch.setattr(sys, "argv", ["informe_uso.py"])
    return e


def _posts(monkeypatch, respuestas=()):
    posts, resp = [], list(respuestas)

    class _Resp:
        def __init__(self, code):
            self.status_code, self.ok = code, code == 200

        def json(self):
            return {"ok": self.status_code == 200, "result": {"message_id": 9}}

    def post(url, json=None, timeout=None):
        assert url == URL
        posts.append(dict(json))
        r = resp.pop(0) if resp else 200
        if r == "caida":
            raise ConnectionError("prueba: sin red")
        return _Resp(r)

    monkeypatch.setattr(I, "requests", types.SimpleNamespace(post=post))
    return posts


VIEJO = {"chat_id": str(ADMIN), "text": "📊 <b>Uso del bot de contenido</b> — 03/11 a 02/12 (40 interacciones)\n\n/rutina — 12",
         "parse_mode": "HTML", "disable_web_page_preview": True}


def test_el_informe_sale_sin_sonido_con_las_banderas_del_env_del_bot(harness, monkeypatch, capsys):
    """El caso de Leo: mañana 09:30 el cron manda el informe; con el semáforo prendido en el env del bot, llega sin sonido."""
    tr, _s = harness
    _env_del_bot(monkeypatch)
    monkeypatch.setattr(tr, "ultimo_leo", None)
    posts = _posts(monkeypatch)
    I.main()
    assert posts == [dict(VIEJO, disable_notification=True)]
    assert "semáforo: sin sonido" in capsys.readouterr().out
    assert len(tr._cola) == 1                                                            # la Guardia lo anotó


def test_inversion_con_la_bandera_apagada_sale_byte_a_byte_como_antes(harness, monkeypatch, capsys):
    tr, _s = harness
    _env_del_bot(monkeypatch, JEFE_SILENCIO="0")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    posts = _posts(monkeypatch)
    I.main()
    assert posts == [VIEJO]
    assert "semáforo: como siempre" in capsys.readouterr().out


def test_sin_harness_sale_como_antes(monkeypatch):
    _env_del_bot(monkeypatch)
    monkeypatch.setattr(I, "_rtg", lambda: None)
    posts = _posts(monkeypatch)
    I.main()
    assert posts == [VIEJO]


def test_si_telegram_rechaza_lo_cambiado_sale_el_original(harness, monkeypatch):
    tr, _s = harness
    _env_del_bot(monkeypatch)
    monkeypatch.setattr(tr, "ultimo_leo", None)
    posts = _posts(monkeypatch, respuestas=[400, 200])
    I.main()
    assert posts == [dict(VIEJO, disable_notification=True), VIEJO]


def test_si_telegram_falla_el_cron_no_se_borra(harness, monkeypatch):
    """El cron borra su archivo solo si el informe salió (`&& rm`): un 500 tiene que dar código de salida distinto de 0."""
    tr, _s = harness
    _env_del_bot(monkeypatch)
    monkeypatch.setattr(tr, "ultimo_leo", None)
    _posts(monkeypatch, respuestas=[500])
    with pytest.raises(SystemExit) as ex:
        I.main()
    assert ex.value.code == 1


def test_sin_red_lanza_como_antes(harness, monkeypatch):
    tr, _s = harness
    _env_del_bot(monkeypatch)
    monkeypatch.setattr(tr, "ultimo_leo", None)
    _posts(monkeypatch, respuestas=["caida"])
    with pytest.raises(ConnectionError):
        I.main()


def test_dry_run_no_manda_y_dice_que_haria_el_semaforo(harness, monkeypatch, capsys):
    tr, _s = harness
    _env_del_bot(monkeypatch)
    monkeypatch.setattr(tr, "ultimo_leo", None)
    posts = _posts(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["informe_uso.py", "--dry-run"])
    I.main()
    out = capsys.readouterr().out
    assert posts == [] and "Uso del bot de contenido" in out and "semáforo: sin sonido" in out
    assert TOKEN not in out


def test_no_pisa_lo_que_ya_esta_en_el_entorno(harness, monkeypatch):
    """Si el proceso ya trae una variable (p. ej. alguien corre el informe con SILENCIO_ROJO=0 a mano), gana la del proceso."""
    tr, _s = harness
    _env_del_bot(monkeypatch)
    monkeypatch.setenv("JEFE_SILENCIO", "0")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    posts = _posts(monkeypatch)
    I.main()
    assert posts == [VIEJO]

