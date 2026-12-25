from ripser_smoke import exercise
def test_original_ripser_barcode(request,monkeypatch):
    exercise('ripser',request,monkeypatch)
