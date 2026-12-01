"""Resiliência da atualização de dados: uma fonte fora do ar não pode derrubar a publicação das demais."""
import json

import pytest

import build
from src.empirico import fontes

CSV_MINIMO = ("Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha\n"
              "Tesouro Prefixado;01/01/2029;19/11/2026;13,10;13,22;700,00;699,00;699,00\n")


@pytest.fixture
def cache_temporario(tmp_path, monkeypatch):
    monkeypatch.setattr(fontes, "CACHE", tmp_path)
    monkeypatch.setattr(fontes, "AVISOS", [])
    monkeypatch.setattr(fontes.time, "sleep", lambda s: None)        # sem esperas reais nos testes
    return tmp_path


def _conexao_derrubada(*a, **k):
    raise ConnectionResetError(104, "Connection reset by peer")


def test_tesouro_fora_do_ar_usa_copia_anterior(cache_temporario, monkeypatch):
    import os, time as _t
    arq = cache_temporario / "PrecoTaxaTesouroDireto.csv"
    arq.write_text(CSV_MINIMO, encoding="utf-8")
    antigo = _t.time() - 7 * 24 * 3600                                  # cópia da semana anterior
    os.utime(arq, (antigo, antigo))
    monkeypatch.setattr(fontes, "_get", _conexao_derrubada)
    df = fontes.tesouro_direto(renovar=True)
    assert len(df) == 1 and df["taxa"].iloc[0] == pytest.approx(13.10)
    assert any("Tesouro Direto" in a and "cópia de" in a for a in fontes.AVISOS)


def test_tesouro_fora_do_ar_sem_copia_falha(cache_temporario, monkeypatch):
    monkeypatch.setattr(fontes, "_get", _conexao_derrubada)
    with pytest.raises(ConnectionResetError):
        fontes.tesouro_direto(renovar=True)


def test_cache_json_usa_copia_anterior(cache_temporario):
    (cache_temporario / "copom.json").write_text(json.dumps([{"a": 1}]), encoding="utf-8")
    assert fontes._cache_json("copom.json", lambda: _conexao_derrubada(), renovar=True) == [{"a": 1}]
    assert fontes.AVISOS


def test_get_repete_com_espera_crescente(monkeypatch):
    esperas, chamadas = [], []
    monkeypatch.setattr(fontes.time, "sleep", esperas.append)

    def urlopen(req, timeout):
        chamadas.append(req.full_url)
        raise ConnectionResetError(104, "reset")
    monkeypatch.setattr(fontes.urllib.request, "urlopen", urlopen)
    with pytest.raises(ConnectionResetError):
        fontes._get("https://exemplo/arquivo.csv", binario=True, tentativas=4, espera=5.0)
    assert len(chamadas) == 4 and esperas == [5.0, 10.0, 20.0]
    assert all("nc=" in u for u in chamadas[1:])                      # novas tentativas evitam caches intermediários


def test_etapa_com_falha_vira_aviso_e_nao_interrompe():
    avisos = []
    assert build.etapa("Fonte instável", _conexao_derrubada, avisos) is False
    assert build.etapa("Fonte estável", lambda: "ok", avisos) is True
    assert len(avisos) == 1 and "Fonte instável" in avisos[0] and "versão anterior" in avisos[0]


def test_avisos_vao_para_o_resumo_do_github(tmp_path, monkeypatch, capsys):
    resumo = tmp_path / "resumo.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumo))
    build.relatar_avisos(["Tesouro Direto: conexão derrubada. Mantida a versão anterior."])
    assert "::warning" in capsys.readouterr().out
    assert "Tesouro Direto" in resumo.read_text(encoding="utf-8")


def test_copia_recente_do_curl_dispensa_novo_download(cache_temporario, monkeypatch):
    """No robô, o curl baixa antes; o Python reaproveita a cópia recente em vez de baixar de novo."""
    (cache_temporario / "PrecoTaxaTesouroDireto.csv").write_text(CSV_MINIMO, encoding="utf-8")
    chamadas = []
    monkeypatch.setattr(fontes, "_get", lambda *a, **k: chamadas.append(a) or b"")
    df = fontes.tesouro_direto(renovar=True)
    assert chamadas == [] and len(df) == 1 and fontes.AVISOS == []


def test_copia_antiga_forca_novo_download(cache_temporario, monkeypatch):
    import os, time as _t
    arq = cache_temporario / "PrecoTaxaTesouroDireto.csv"
    arq.write_text(CSV_MINIMO, encoding="utf-8")
    antigo = _t.time() - 3 * 24 * 3600
    os.utime(arq, (antigo, antigo))
    monkeypatch.setattr(fontes, "_get", _conexao_derrubada)
    fontes.tesouro_direto(renovar=True)
    assert any("cópia de" in a for a in fontes.AVISOS)          # tentou baixar, falhou e informou a data da cópia
