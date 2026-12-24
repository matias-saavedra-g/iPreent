# Changelog

Each `## vX.Y.Z` section becomes the notes of that GitHub Release.

## Unreleased
**QR codes and barcodes for everything**: choose what the code is for, fill in the fields, and the app writes it the way
phones and scanners expect. In the phone app, Windows, the command line and the HTTP API, in English and Spanish.
- **14 kinds of QR code**: link, text, Wi-Fi, contact, WhatsApp, phone call, SMS, email, location, calendar event, social
  profile, SEPA bank transfer, Bitcoin and two-step login (TOTP) backup.
- **14 kinds of barcode**: Code 128, EAN-13, EAN-8, UPC-A, UPC-E, ISBN, ITF-14, GS1-128 (batch and expiry), Code 39,
  Interleaved 2 of 5, Codabar, Data Matrix, PDF417 and Aztec.
- Mistakes are caught before printing: check digits are added or checked, and so are IBANs, dates and Wi-Fi password lengths.
- Three sizes, how much damage a QR code survives, a text below, and what the code holds written out for people.
- Barcodes too long for the paper turn along it on their own, instead of failing. The apps warn when bars are so thin that they
  may not scan.
- Codes print sharper to scan: QR codes now have the full white border, and accents always go in as UTF-8.
- **Command line**: `ipreent code wifi "My network" "password"`; `ipreent code` lists every kind. **HTTP API**: `GET /codes`, and
  `"type"` in `POST /qr` and `POST /barcode`; plain text works as before.
- Wi-Fi passwords and two-step keys are not remembered by the apps. On Android a two-step login code isn't kept in the history;
  a printed Wi-Fi code is, as a picture.

## v0.13.0
**Search in Templates**, by name or by what you mean, in English and Spanish: "boda" finds the monograms, "gatito" the
cat stamp. It forgives typos, shows results as you type and works without internet.
- **Android**: a search field above the gallery, a *Recent* chip (the last 12 you printed), and a *Similar* section for
  designs that don't have your word but are close in meaning. The gallery is also lighter on modest phones.
- **Windows**: a search box (Ctrl+F; Enter picks the first), a list of categories with how many designs each has,
  *Recent*, and *Show all*, a full page of thumbnails. *Add SVG…* and the folder are now in the *Mine* button. The gallery
  opens without the wait: thumbnails are drawn in the background as they come into view. Designs with many text boxes
  scroll.
- **Command line**: `ipreent template --search wedding`. **HTTP API**: `GET /templates?q=wedding`.

**46 new templates** (174 in total), made for sticker and pastel paper, with three new categories: *Journal*,
*Coupons & tickets* and *Games*.
- Home labels: freezer, leftovers, spices, moving box, fragile, cables, plants, seeds, Wi-Fi card.
- Journal: habit, mood, month and water trackers, my day, decorative strips, bookmark, reading log.
- Books and school: bookplate, exercise book, if found, great job, reward card.
- Homemade gifts: handmade by, homemade treats, mix in a jar, candle or soap, recipe card.
- Notes and plans: while you were out, lunch box note, important flag, emergency numbers, week plan, chore chart.
- Coupons and tickets: good for..., love coupons, movie night, raffle, admit one, party invitation.
- Games: tic-tac-toe, road trip bingo, colouring strip, treasure hunt, fortune message, secret code, categories game.
- For your own SVGs: `ip:tags` adds words to find them by.

## v0.12.0
**81 new templates for letters**, made for self-adhesive paper. Each takes your own text, in English and Spanish.
- **Envelope seals** (*Sellos de sobre*): 47 seals for the back flap. Wax-style seals, monograms, laurel and flower
  borders, "Open when...", donut, cookie, birthday, Christmas, every holiday in the gallery, a wrap-around band, a sheet
  of four mini seals, and a wizard-school set: owl post, crest, potion, castle, wizard hat, winged ball, express train.
- **Stamps** (*Estampillas*): 34 play stamps with a perforated edge, a made-up value and your own post office, two
  postmarks to stick over them, a blank one to draw in and a sheet of four minis. They are not postage: use them on
  letters you hand over.
- A return address label.
- Themed ones also show under their theme: a Christmas seal is in Christmas and in Envelope seals.
- For your own SVGs and the API: `ip:category` takes several categories separated by spaces, and `GET /templates` also
  returns `categories`.

## v0.11.0
**Ruler is now Measurements** (*Mediciones* in Spanish), and it opens on a gallery of thumbnails like Templates, in two
groups: *Measure* and *Drilling guides*. Tap one to set its sizes over the exact preview; back returns to the gallery.

**Drilling guides**: tape the strip on and drill through the crosses. The white inside each circle is the bit's size.
- **One hole**: centred, or a set distance from the side and/or the top; a solid cut line marks that edge, so you can
  trim the paper and butt it against the edge or corner of the board (`ipreent ruler hole 8 --edge 20 --start 15`).
- **Two holes**: any distance apart along the paper, for cabinet handles (64, 96, 128, 160, 192 mm), towel rails,
  shelf brackets (`ipreent ruler pair 4 128`).
- **Row of holes**: evenly spaced, by the distance between neighbours or by the length from the first centre to the
  last, for shelf pins (5 mm every 32 mm), hooks, pegs (`ipreent ruler row 5 4 32 --edge 37`).
- **Four corners**: the corners of a rectangle, with an optional fifth hole in the middle, dotted outline and
  diagonals (`ipreent ruler corners 4 32 32 --centre 20`).
- **Bolt circle**: N holes on a circle measured through their centres (PCD), optional centre hole, can be turned half a
  step (`ipreent ruler circle 5 40 6`).
- **Hole grid**: columns × rows (`ipreent ruler holegrid 3 4 3 10 10`).
- Distances can be measured between centres, across the gap between the holes, over their outside edges or from the
  first centre to the last (`--mode`); the printed numbers are always centre to centre. The apps say so when holes
  would overlap or the pattern doesn't fit across the paper.

**Hole & bolt gauge**: print only the sizes you need (`ipreent ruler holes 3 10`).

The Android preview of a long print now shows its start instead of its middle.

## v0.10.0
**Downloads**
- `iPreent-v0.10.0.apk`: Android app (Android 8+). Installs over v0.9.0. Also available through Obtainium (see README).
- `iPreent-v0.10.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.10.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**Measuring templates in the Ruler tool**: pick what to print in the Android app, the Windows app or the command
line. Each one is as accurate as the ruler and uses its feed correction too:
- **Grid**: graph paper across the whole print head, any length (`ipreent ruler grid 150`). Dotted every millimetre,
  solid every 5 mm, thick and numbered every centimetre.
- **Rectangle**: an outline of exactly W × H mm, up to the print head across (48 mm on 58 mm paper) and up to a metre
  along, with a centre cross (`ipreent ruler rect 30 50`). For cutting, marking out or checking a size.
- **Hole & bolt gauge**: circles from 1 to 24 mm for drill bits, bolts (M6 = 6 mm), pins and tubes
  (`ipreent ruler holes`).
- **Ring sizer**: circles for US sizes 3 to 13 in half sizes, each with its EU size (`ipreent ruler rings`).
- **Protractor**: a half protractor about 9 cm across, a tick every degree (`ipreent ruler protractor`).

On circles, the white inside the line is the size: lay the bolt, bit or ring on it and find the one it just covers.

## v0.9.0
**Downloads**
- `iPreent-v0.9.0.apk`: Android app (Android 8+). Installs over v0.8.1. Also available through Obtainium (see README).
- `iPreent-v0.9.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.9.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**Ruler**, a new tool in the Android app, the Windows app and the command line (`ipreent ruler 150`): a millimetre
ruler along the paper (1 to 100 cm) with a scale across the paper. Each tick is placed on its own, so it stays within
1/16 mm however long it is. Film the paper while it prints to measure your printer's real speed: the big centimetre
numbers and a timing track that switches every millimetre make it easy to count millimetres between frames. If a
printed 100 mm measures a little differently on a good ruler, enter what you read and rulers correct for it.

**Food templates**: a new *Food* category with cute designs, junk and healthy: burger, pizza slice, fries, hot dog
(*completo* in Spanish), donut, ice cream, avocado, apple, broccoli and a salad bowl, each with a title and a message.
English and Spanish.

**Countdowns no longer vanish early**: the printer often says it's ready seconds before the paper stops, and the
queue used to mark the print done right then (a 13 s countdown gone after 2-3 s). Now the estimate wins: a print
stays *printing*, with its countdown, until its estimated time is up, and only then does the next one start.

**Lengths are exact now**: the printers listed as "200 dpi" really have 8 dots per mm (203.2 dpi). Paper lengths,
time estimates, measured speeds and the print width in the printer details were 1.6 % too long (48.8 mm instead of
48.0 mm).

## v0.8.1
**Downloads**
- `iPreent-v0.8.1.apk`: Android app (Android 8+). Installs over v0.8.0. Also available through Obtainium (see README).
- `iPreent-v0.8.1-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.8.1.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**The Windows app and the command line in Spanish.** Every screen, message, option help, template name and
example text, following the system language like the Android app (Spanish → Spanish, anything else → English; any
text without a translation shows in English). The debug settings have a *Language* setting to force English or
Spanish: in the Windows app (printer menu › Debug settings, hold Shift; the app restarts to apply it) and on the
command line (`ipreent settings language es|en|system`). The HTTP API keeps its messages in English.

## v0.8.0
**Downloads**
- `iPreent-v0.8.0.apk`: Android app (Android 8+). Installs over v0.7.0. Also available through Obtainium (see README).
- `iPreent-v0.8.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.8.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**Android app in Spanish.** Every screen, message, template name and example text now comes in Spanish, and the app
follows the system language (Spanish → Spanish, anything else → English). The debug settings (tap the printer's
name 7 times) have a new **Language** setting to force English or Spanish while testing. The Windows app and the
command line are still English only (no changes there in this version). Anything not translated shows in English.

## v0.7.0
**Downloads**
- `iPreent-v0.7.0.apk`: Android app (Android 8+). Installs over v0.6.0. Also available through Obtainium (see README).
- `iPreent-v0.7.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.7.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**Christmas and holiday templates** (all versions): 17 new designs. Christmas: a tree, a gift tag with holly, an
ornament with a name, a letter to the Viejito Pascuero (a wish list that grows), a snowflake frame, a countdown
with candy canes, a stocking and a wreath. Other holidays celebrated in Chile: New Year, Fiestas Patrias (kite,
flag and bunting), Halloween, Valentine's, Easter, Mother's, Father's, Children's and Teachers' Day. No
Thanksgiving. Templates in season come first in the Android and Windows galleries, with their chip first too
(Christmas from 1 November to 26 December). Your own SVGs can have a season too (`ip:season`, docs/TEMPLATES.md).
On Windows the category chips now scroll sideways, so the window can still be made narrow.

**Print times assume 10 mm/s.** Timing real prints wasn't reliable, so estimates no longer learn from them: they
use the printer's slowest nominal speed, 10 mm/s, at every darkness, so a queued print is never promised too
early. Prints are still timed and logged, only to check later (`ipreent bench` still measures the speed).
**Debug settings** change the speed the estimates use, only to test another figure:
- Android: tap the printer's name in the printer sheet 7 times.
- Windows: hold Shift while opening the printer menu → *Debug settings…*.
- Command line: `ipreent settings paper-speed 12` (`reset` goes back to 10). Shared with the Windows app.

## v0.6.0
**Downloads**
- `iPreent-v0.6.0.apk`: Android app (Android 8+). Installs over v0.5.1. Also available through Obtainium (see README).
- `iPreent-v0.6.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.6.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**Templates** (all versions): 20 cute designs to fill in with your own text and print: hearts, a love letter, frames
(scalloped, starry, ribbon, cloud, speech bubble), to-do, shopping and "things I love" lists, a sticky note, a
reminder, a sunshine note, birthday, thank-you, confetti and gift-tag cards, a jar label and a name tag. Text shrinks
to fit the design; lists, frames and notes grow longer when you write more. Two bundled fonts (Fredoka, Pacifico) so
they look the same everywhere. Your own SVG files work too (docs/TEMPLATES.md shows how to add text boxes).
- Android: Create › Templates: category chips, a gallery of previews, then the text boxes over the exact print
  preview. *Your own SVG* adds a file to Mine.
- Windows: Templates mode with chips, a strip of previews and the text boxes; *Add SVG…* or drop an `.svg` on the
  window. HTTP API: `GET /templates`, `POST /template`.
- Command line: `ipreent template` lists them, `ipreent template big-heart "Te quiero"` prints one, `--set`,
  `--fields`, `--preview`.
- The command line now needs Python 3.10 or newer (it already said so in INSTALL.txt) and installs `resvg_py`.

**Downloads**
- `iPreent-v0.5.1.apk`: Android app (Android 8+). Installs over v0.5.0. Also available through Obtainium (see README).
- `iPreent-v0.5.1-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.5.1.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

**Print times that match the printer.** Estimates started at 40 mm/s (the listing's "40 ppm"), which was far too
fast. They now start from the nominal 15 mm/s at the lightest darkness down to 10 mm/s at the darkest, since a
darker print heats each line for longer. Every app learns a separate speed for each darkness level from your own prints, and
levels you haven't printed at are worked out from the ones you have. Speeds learnt by earlier versions mixed all
darkness levels, so they're dropped and learnt again.
- Android: the printer sheet shows the speed at the chosen darkness; the time under Print follows the darkness slider.
- Windows: the time under the preview follows the darkness and copies.
**Printer details in the settings** (all versions): which paper to buy (57 mm thermal roll for the SC03h),
whether it takes die-cut labels, print width and resolution. Android: printer sheet; Windows: printer menu › Printer
details…; command line: `ipreent settings`.
- Command line: `ipreent bench` prints one short strip per darkness (lightest, normal, darkest by default; about
  11 cm of paper), times each and shows how much darkness slows the printer. `ipreent settings` lists the speed at
  every darkness. The help for `--speed` said the wrong direction: a higher value prints slower.

## v0.5.0
**Downloads**
- `iPreent-v0.5.0.apk`: Android app (Android 8+). Installs over v0.4.1. Also available through Obtainium (see README).
- `iPreent-v0.5.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.5.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt`.

iPreent is now open source under the MIT license.

**See that it's printing, and don't print twice by accident** (all versions): pressing Print sends a paper slip
flying into the queue, the queue counts down the time left, and pressing Print again while something is printing
asks before adding it to the queue. Print times start from the printer's 40 mm/s and learn your printer's real
speed from each print. The command line asks `[Y/n]` (`-y` / `--no-wait` for scripts), has `ipreent queue`, and
waits for the Windows app instead of failing to connect.

**New home screen on Android**: three tabs (Create, Queue, History) instead of seven squeezed ones. Create shows
every tool at once, the most used ones biggest; Photo and Document are now separate tools (documents print sharp).
The Windows app gets the same Photo/Document split and orders its modes the same way. Plain `ipreent` now shows an
overview with the most used commands.

**Printer settings are easier to find**: the printer button has a gear and opens a settings sheet (Android) or
menu (Windows card) with darkness, status and battery, find/change and forget. CLI: `ipreent settings`.

**Security**: the Windows HTTP API (local mode) now refuses requests from web pages, so a website can't print on your printer.

## v0.4.1
The Android app is now signed with the permanent iPreent release key, so from this version on each new APK
installs over the previous one and keeps your settings, queue and history.

**Downloads**
- `iPreent-v0.4.1.apk`: Android app (Android 8 or newer). **One last time**, uninstall any iPreent already on
  the phone (including v0.4.0, which was signed with a temporary key) before installing this one.
- `iPreent-v0.4.1-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.4.1.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt` inside.

No other changes from v0.4.0.

## v0.4.0
First published release.

**Downloads**
- `iPreent-v0.4.0.apk`: Android app (Android 8 or newer). If an older iPreent build is installed, uninstall it
  first (it was signed with a different key).
- `iPreent-v0.4.0-portable.exe`: Windows app. One file, no install, no Python.
- `ipreent-cli-v0.4.0.zip`: command line for Windows, Linux and macOS. Needs Python 3.10+; see `INSTALL.txt` inside.

**New: receipts (BOLETA)** in all versions (CLI, Windows app, HTTP API `POST /receipt`, Android):
business name, address and website, products with quantity and price, item count, total in Chilean pesos
(`$12.990`) and a Code 128 barcode. The receipt number is the print date and time, so nothing is stored or synced
between devices. It's a printout, not an SII tax document.

**Already in the apps:** photos and PDFs with dithering, text, checklist, banner, QR and barcode; print queue and
history (Android); share sheet and Android print service; Windows tray, Ctrl+Alt+P clipboard printing,
"Print from any app" printer, and a local HTTP API.
