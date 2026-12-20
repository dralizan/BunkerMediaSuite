from core.dovi_analysis import parsear_resumen, recomendacion


def test_parsear_resumen():
    assert parsear_resumen("Summary:\n  Frames: 240\n  Profile: 7 (FEL)\n  DM version: 1") == "FEL"
    assert parsear_resumen("Summary:\n  Profile: 7 (MEL)\n") == "MEL"
    assert parsear_resumen("Summary:\n  Profiles: 7 (FEL, MEL), 8\n") == "FEL+MEL"
    assert parsear_resumen("Summary:\n  Profile: 8\n") is None
    assert parsear_resumen("") is None


def test_recomendacion():
    assert "sin pérdida" in recomendacion("7", "MEL")
    assert "FEL" in recomendacion("7", "FEL")
    assert "no se toca" in recomendacion("8", None)
    assert "No se toca" in recomendacion(None, None)


def test_parsear_perfil():
    from core.dovi_analysis import parsear_perfil

    assert parsear_perfil("Summary:\n  Profile: 7 (FEL)\n") == "7"
    assert parsear_perfil("Summary:\n  Profile: 8\n") == "8"
    assert parsear_perfil("Summary:\n  Profile: 5\n") == "5"
    assert parsear_perfil("nada") is None


def test_describir_formato():
    from core.dovi_analysis import describir_formato

    assert describir_formato("7", None, "FEL") == "Dolby Vision P7 FEL"
    assert describir_formato("7", None, "MEL") == "Dolby Vision P7 MEL"
    assert describir_formato("8", 1) == "Dolby Vision P8.1"
    assert describir_formato("8", 4) == "Dolby Vision P8.4"
    assert describir_formato("5") == "Dolby Vision P5"
    assert describir_formato(None, transfer="smpte2084") == "HDR10 (sin Dolby Vision)"
    assert describir_formato(None, transfer="arib-std-b67") == "HLG (sin Dolby Vision)"
    assert describir_formato(None, transfer="bt709") == "SDR (sin Dolby Vision)"
