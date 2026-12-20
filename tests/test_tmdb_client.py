from core import tmdb_client as t


def test_limpiar_query():
    assert t.limpiar_query("Dune.Part.Two.2024.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.Atmos.mkv", "2024") == "Dune Part Two"
    assert t.limpiar_query("[REC]².2009.1080p.mkv", "2009") == "REC 2"


def test_cn_dentro_de_palabra_no_se_borra():
    assert t.limpiar_query("TECNO CNIDARIA.mkv") == "TECNO CNIDARIA"
    assert t.limpiar_query("Movie CN 2010.mkv", "2010") == "Movie"


def test_score_prefiere_ano_exacto():
    buena = {"title": "Dune", "release_date": "2021-09-15", "popularity": 50}
    vieja = {"title": "Dune", "release_date": "1984-12-14", "popularity": 90}
    orden = t.ordenar_resultados([vieja, buena], "Dune", "2021")
    assert orden[0][2] is buena
    assert orden[0][0] >= t.SCORE_MINIMO
