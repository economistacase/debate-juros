"""Orquestra o projeto: dados (opcional), cenários teóricos, carimbo de versão, testes e verificação no navegador.

Uso:
    python build.py                    # cenários + carimbo + testes + verificação no Chrome (se disponível)
    python build.py --dados            # baixa também os dados do BCB/Focus/Tesouro (requer internet)
    python build.py --sem-navegador    # pula a verificação no Chrome

Com --dados, cada fonte é uma etapa independente: se uma falhar (servidor fora do ar, conexão derrubada),
a versão anterior daquela parte é mantida, as demais seguem e a falha vira um AVISO (no terminal e, no
GitHub Actions, no resumo da execução). Só os testes e a verificação da página podem reprovar o build.
"""
import os
import subprocess
import sys
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))


def etapa(nome: str, funcao, avisos: list[str]) -> bool:
    """Executa uma etapa de dados; em caso de erro, registra o aviso e segue (mantém a versão anterior)."""
    print(f"== 0/4  {nome}", flush=True)
    try:
        resultado = funcao()
        if resultado:
            print(f"   ok: {resultado}")
        return True
    except Exception as e:
        avisos.append(f"{nome}: {type(e).__name__}: {e}. Mantida a versão anterior.")
        print(f"   FALHOU, mantida a versão anterior: {type(e).__name__}: {e}")
        traceback.print_exc(limit=2)
        return False


def relatar_avisos(avisos: list[str]) -> None:
    """Mostra os avisos no terminal e, no GitHub Actions, como anotações e no resumo da execução."""
    if not avisos:
        return
    print("\n== Avisos de atualização (o restante foi publicado normalmente):")
    for a in avisos:
        print(f"   ! {a}")
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning title=Fonte de dados indisponível::{a}")
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write("### Avisos da atualização de dados\n\n" + "\n".join(f"- {a}" for a in avisos) +
                    "\n\nAs demais fontes foram atualizadas e publicadas; as partes acima ficaram com a versão anterior.\n")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from src.teoria import regimes_tfnp
    from src.dados import nota
    from src import publicacao

    avisos: list[str] = []
    if "--dados" in sys.argv:
        from src.dados import bcb, nota_bcb
        from src.empirico import fontes, onda2

        def ler_nota():
            r = nota_bcb.atualizar()
            if r.get("status") != "ok":
                raise RuntimeError(r.get("status"))
            return ", ".join(f"{k}={v}" for k, v in r.items())

        etapa("Nota de Estatísticas Fiscais mais recente (BCB)", ler_nota, avisos)
        etapa("Séries do BCB (SGS + Focus)", lambda: bcb.exportar().relative_to(RAIZ), avisos)
        etapa("Onda 2: Tesouro Direto, Focus e Copom (estimativa de γ e eventos)",
              lambda: onda2.exportar(renovar=True).relative_to(RAIZ), avisos)
        avisos += fontes.AVISOS          # fontes que usaram a cópia anterior sem derrubar a etapa

    print("== 1/4  Nota Fiscal e cenários teóricos")
    print(f"   ok: {nota.publicar().relative_to(RAIZ)}")
    destino = regimes_tfnp.exportar()
    print(f"   ok: {destino.relative_to(RAIZ)} ({destino.stat().st_size / 1024:.1f} KB)")
    from src.teoria import transmissao
    print(f"   ok: {transmissao.exportar().relative_to(RAIZ)}")

    print("== 2/4  Carimbo de versão nos CSS/JS (evita cache antigo no navegador)")
    for arq in publicacao.carimbar_todas():
        print(f"   ok: {arq}")

    print("== 3/4  Testes de consistência", flush=True)
    codigo = subprocess.call([sys.executable, "-m", "pytest", "-q", "tests"], cwd=RAIZ)
    if codigo == 0 and "--sem-navegador" not in sys.argv:
        print("== 4/4  Verificação da página no navegador", flush=True)
        codigo = subprocess.call([sys.executable, str(RAIZ / "tools" / "verificar_pagina.py")], cwd=RAIZ)

    relatar_avisos(avisos)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
