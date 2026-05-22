# PST Viewer 📬

Mac için geliştirilmiş, **pip gerektirmeyen** basit bir PST e-posta görüntüleyici.

Microsoft Outlook'un `.pst` ve `.ost` dosyalarını açar; klasör ağacı, e-posta listesi ve içerik önizlemesiyle kullanımı kolay bir arayüz sunar.

---

## Özellikler

- 📁 PST klasör ağacı gezgini
- 📋 E-posta listesi (gönderen, konu, tarih)
- 📖 E-posta içeriği önizleme (plain-text ve HTML)
- 📎 Ek dosyaları görüntüleme ve kaydetme
- 🔍 Tüm maillerde global arama
- 🔍 Açık mail içinde arama (vurgulama)
- 📥 Tüm ekleri otomatik toplu indirme
- Türkçe arayüz

---

## Gereksinimler

- macOS (Apple Silicon veya Intel)
- Python 3.8+
- `libpst` (Homebrew üzerinden)

```bash
brew install libpst
```

> **Not:** `libpff-python` gibi pip paketlerine gerek yoktur.  
> Uygulama yalnızca `readpst` komutunu ve Python standart kütüphanesini kullanır.

---

## Kurulum

```bash
# 1. Depoyu klonla
git clone https://github.com/burakvergi/pst-viewer.git
cd pst-viewer

# 2. Bağımlılığı kur
brew install libpst

# 3. Çalıştır
python3 pst_viewer.py
```

### Python 3.11 (Homebrew) ile çalıştırma

Sistem Python'u uyumsuzsa Homebrew Python kullanın:

```bash
brew install python@3.11 python-tk@3.11
/opt/homebrew/bin/python3.11 pst_viewer.py
```

---

## Kullanım

1. **Dosya › PST Dosyası Aç** veya `📂 PST Aç` butonuna tıklayın
2. Sol panelden klasör seçin
3. Ortadaki listeden e-posta seçin → sağda içerik görünür
4. **Tüm Maillerde Ara** ile anahtar kelime arayın
5. **📥 Tüm Ekleri İndir** ile ekleri toplu kaydedin

---

## Desteklenen Formatlar

| Format | Destek |
|--------|--------|
| `.pst` | ✅ |
| `.ost` | ✅ |
| HTML gövdeli e-postalar | ✅ |
| Plain-text gövdeli e-postalar | ✅ |
| Ek dosyalar (PDF, DOCX, resim vb.) | ✅ |

---

## Ekran Görüntüsü

```
┌─────────────────┬──────────────────────────────┬────────────────────────────┐
│  Klasörler      │  E-postalar                  │  İçerik                    │
│                 │  Gönderen  │ Konu  │ Tarih   │  Konu: ...                 │
│  📁 Gelen Kutusu│  ...       │ ...   │ ...     │  Gönderen: ...             │
│  📁 Gönderilmiş │  ...       │ ...   │ ...     │  ─────────────────────     │
│  📁 Silinmiş    │  ...       │ ...   │ ...     │  E-posta içeriği...        │
└─────────────────┴──────────────────────────────┴────────────────────────────┘
```

---

## Lisans

MIT License — dilediğiniz gibi kullanabilirsiniz.
