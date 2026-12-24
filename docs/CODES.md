# QR codes and barcodes

What the *QR & barcode* tool can print, why each format is written the way it is, and what was left out.
The list with its fields, help and errors, in English and Spanish, is one file: `ipreent/codes.json` (copied to
`android/app/src/main/assets/codes.json`; a test checks they match). `ipreent code` lists it, `ipreent code wifi --fields`
shows what a kind needs, and `GET /codes` gives it to programs.

All codes are **static**: the data is in the code itself. There is no redirect in between, so nothing expires.

## Inside a QR code
A QR code only holds text. What makes a phone join a network or save a contact is a convention about how that text starts.

| Kind | Written as | Why this way |
|---|---|---|
| `link` | the address, `https://` added if missing | |
| `text` | as typed | also for payment codes another app gives as text (Pix, UPI) |
| `wifi` | `WIFI:T:WPA;S:name;P:password;;` | `T:WPA` covers WPA, WPA2 and WPA3: the WPA3 specification allows no other value there. *WPA3 only* adds `R:1`. Many apps, Android's own sharing included, write `T:SAE`, which is not in the specification. `\ ; , : "` get a backslash: the specification asks for percent-encoding, but Android's parser doesn't undo it |
| `contact` | vCard 3.0 | MeCard is shorter but has no agreed place for company and job title; on 48 mm paper a normal vCard still gets squares of 0.5 mm |
| `whatsapp` | `https://wa.me/<number>?text=` | needs the country code, without + or zeros |
| `phone`, `sms`, `email` | `tel:`, `SMSTO:number:text`, `mailto:` | `SMSTO:` is what ZXing and Binary Eye read; `mailto:` instead of the older `MATMSG:` |
| `location` | a Google Maps link, or `geo:lat,lon` | the link opens on any phone and takes an address; `geo:` works offline, but not on every phone |
| `event` | `VCALENDAR` with one `VEVENT` | times are local, without a zone: 19:30 on the paper is 19:30 where the event is. Phones disagree on this one, so print the date below |
| `social` | the profile's address | Instagram, Facebook, TikTok, YouTube, X, Telegram, LinkedIn, GitHub, PayPal.Me |
| `sepa` | EPC069-12 version 002 | IBAN checked; always error correction M, as the guideline asks |
| `bitcoin` | BIP 21 | checks the shape of the address, **not** its checksum |
| `otp` | `otpauth://totp/` | the key is not saved in the settings nor, on Android, in the history |

Text with accents or emoji goes in as UTF-8. Encoders use Latin-1 for `ñ` if they aren't told, and the scanner has to guess.

## Barcodes and other codes

| Kind | Holds | Use |
|---|---|---|
| `code128` | any plain text | your own labels: stock, shelves, orders |
| `ean13`, `ean8` | 13 / 8 digits | products, almost everywhere |
| `upca`, `upce` | 12 / 8 digits | products in the USA and Canada |
| `isbn` | an ISBN, 10 or 13 digits | books (it is an EAN-13) |
| `itf14` | 14 digits | cartons |
| `gs1` | `(01)…(17)…(10)…` | GS1-128: product, expiry, batch in one code |
| `code39`, `itf`, `codabar` | capitals and digits / pairs of digits / digits | when an older system asks for them |
| `datamatrix` | any text but emoji | very small labels |
| `pdf417` | a paragraph | documents, ID-card style |
| `aztec` | any text | tickets |

- **Check digits** are added when missing and checked when present, so a number that already has one doesn't get a second.
- A **product number** for sale in other shops has to come from [GS1](https://www.gs1.org/). For your own shop use an EAN-13 that
  starts with 2, the range kept for internal use.

## On paper
The head prints 8 dots per mm, so a bar can be 0.25 or 0.375 mm wide, nothing between.
- Every bar and square is a whole number of dots; nothing is scaled or smoothed.
- White border: 4 squares round a QR, 11 bars beside an EAN-13, 10 beside the other barcodes.
- **Large** fills the paper. An EAN-13 gets bars of 0.375 mm (GS1 asks for 0.264 to 0.660). A long Code 128 would need thinner
  bars than 0.25 mm, so it is **turned along the paper** by itself; *Print along the paper* does it for any barcode.
- Under 3 dots per bar the apps warn that it may be hard to scan.

## Not included
- **Micro QR, rMQR**: phone cameras can't be relied on to read them ([Scandit](https://www.scandit.com/products/barcode-scanner/symbologies/micro-qr-code/)
  says the iPhone's doesn't; another test says recent ones do). Data Matrix does the same job.
- **"Dynamic" QR codes**: a link to somebody's server that forwards to yours, and stops when they want.
- **UPI, Pix**: they need the payment service's own rules; print the text those apps give you with *Text*.
- **Chilean bank transfers**: an interoperable QR is being prepared by the Banco Central and the banks (the “Pix chileno”,
  [August 2026](https://www.theclinic.cl/2026/08/06/los-planes-del-banco-central-para-impulsar-un-sistema-de-pago-al-estilo-pix-como-funciona-el-formato-con-qr-brasileno-que-inspira-al-proyecto/)),
  but no published format was found. Worth adding when there is one. Until then, *Text* with the account details works for people,
  not for bank apps.
- **Company Wi-Fi (WPA2-EAP)**: Android's own parser doesn't support it.
- **Code 93, MSI, postal codes**: nobody was found asking for them on labels printed at home.

## Sources (read 24 December 2026)
By weight: first what a specification or a phone's own code says, then projects by GitHub stars that are still
maintained, then opinions.
1. **Specifications and phone code**: WPA3 specification 3.x, section 7 (through the
   [text quoted here](https://stevetech-me.pages.dev/posts/wifi-qr-codes-are-broken); the PDF needs a login),
   [IANA `WIFI:`](https://www.iana.org/assignments/uri-schemes/prov/wifi),
   [Android's `WifiUriParser`](https://android.googlesource.com/platform/packages/modules/Wifi/+/refs/heads/android15-release/framework/java/android/net/wifi/WifiUriParser.java),
   [Google Maps URLs](https://developers.google.com/maps/documentation/urls/get-started),
   [GS1 on quiet zones](https://www.gs1uk.org/knowledge-hub/barcodes/what-is-a-quiet-zone) and
   [sizes](https://ref.gs1.org/standards/genspecs/gscn/2022/GSCN_22-031_ASP.pdf).
2. **GitHub** (stars, last push): [zxing](https://github.com/zxing/zxing) 34,412, Dec 2026, and its
   [Barcode Contents](https://github.com/zxing/zxing/wiki/Barcode-Contents) page;
   [Nayuki's QR generator](https://github.com/nayuki/QR-Code-generator) 6,876, Nov 2026;
   [JsBarcode](https://github.com/lindell/JsBarcode) 5,905, Jun 2026;
   [Binary Eye](https://github.com/markusfisch/BinaryEye) 2,579, Dec 2026 (its presets and parsers were the closest model);
   [MiniQR](https://github.com/lyqht/mini-qr) 2,486, Dec 2026 ([what its users ask for](https://github.com/lyqht/mini-qr/issues/58));
   [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) 2,159, Dec 2026 (used here);
   [qifi](https://github.com/evgeni/qifi) 1,213, Jul 2025; [zint](https://github.com/zint/zint) 839, Dec 2026;
   [segno](https://github.com/heuer/segno) 830, Jul 2026 (used here).
3. **Reddit**, read through Gemini: it could not see votes or dates, so those findings are **unranked and unchecked**. They say:
   people print mostly Wi-Fi, links on storage boxes and contacts; free "dynamic" codes that stop working after a trial are the
   great complaint; Code 128 for your own stock; 0.5 mm squares and a full white border on 58 mm printers; adding a second check digit
   is a common mistake. It also said `SMSTO:` fails on Android, which the parsers above contradict.
