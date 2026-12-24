# Templates

174 ready-made designs (hearts, frames, lists, notes, journal stickers, party cards, food, labels, coupons and tickets,
games, envelope seals, stamps, Christmas and other holidays) that you fill in with your own text and print. Same
collection and same look in all three apps:

- **Android**: Create › **Templates**: a search field, category chips (*Recent* among them), a grid of thumbnails; tap
  one to fill in its text boxes over the exact preview, then Print. *Your own SVG* adds any SVG file to **Mine**.
- **Windows**: **Templates** mode: a search box (Ctrl+F), a list of categories with how many designs each has, and a
  strip of thumbnails above the text boxes; the centre shows the exact preview. *Show all* turns the strip into a full
  page, until you choose a template or press Esc. The *Mine* button has *Add SVG…* (or drop an `.svg` on the window) and
  opens the folder where your own designs live.
- **Command line**: `ipreent template` lists them; `ipreent template --search wedding` finds some;
  `ipreent template big-heart "Te quiero"` prints one;
  `--set KEY=TEXT` fills a box by name, `--fields` shows a template's boxes, `--preview out.png` saves a picture.
  `\n` in a text is a new line. Any `.svg` path works as the name.
- **HTTP API** (Windows app): `GET /templates`, or `GET /templates?q=wedding` to search; `POST /template` with
  `{"name": "birthday", "values": {"name": "Yuliana"}}`.

**Seasons**: templates with an `ip:season` (Christmas from 1 November to 26 December, New Year from 15 December to
6 January, Fiestas Patrias in September, ...) come first in the Android and Windows galleries while in season, and
so does their category. The command line keeps file order, so `ipreent template 3` always means the same one.

**Recent** (Android and Windows) holds the last 12 templates you printed.

What you type is remembered per template (Windows: registry; Android: SharedPreferences `templates`).
*Example text* puts the template's sample text back.

## Search
Type what you are looking for, in English or Spanish: `wedding` or `boda` finds the heart garland and the monograms,
though neither word is in their names. It works without internet, in the three apps:
- **Android** and **Windows**: results change as you type and cover the whole collection, whatever category was chosen.
  In Windows, Enter picks the first one; Android puts the ones found by meaning under *Similar*.
- **Command line**: `ipreent template --search "road trip"`; add `--category games` to stay in one category. The numbers
  shown are the ones `ipreent template N` takes. A name that doesn't exist also gets suggestions this way.
- **HTTP API**: `GET /templates?q=wedding` answers the same objects as `GET /templates`, best first, each with
  `"similar"`: `true` if it was found by meaning only.

Two things are compared, for each word typed (little words such as "the" or "de" are skipped, and accents don't matter):
1. **Letters**: the same word, its beginning, a longer form of it, or a typo (words of 5 letters or more, first letter
   right).
2. **Meaning**: how close the word is to the template's words, using a table of 38,162 everyday English and Spanish words
   with 64 numbers each (`words.bin`, 2.8 MB). Words used alike have numbers alike, in both languages.

A template's words are its name, id, categories and `ip:tags`; the example text doesn't count. The built-in ones have their
names in both languages among the tags, so each can be found by either name. Templates that have your
words come first; the *similar* ones follow, 24 at most.

What it can't do: it compares word by word, so it doesn't understand a sentence ("something without hearts" finds
hearts). A word missing from the table is only searched by its letters. Only the letters a-z (with or without accents)
and digits count, so words in other alphabets find nothing.

Code: `ipreent/search.py` ↔ `android/.../Search.kt`, same rules and same numbers (`tests/search_cases.json` holds the
shared cases). The table is made by `tools/build_search_words.py`, which says what to download; it is stored twice, the
same bytes, in `ipreent/search/` and `android/app/src/main/assets/search/`. Run it again when new designs bring words the
table lacks. If the file is missing, searching by letters still works.

## Labels, journal, coupons and games
For sticker and pastel rolls (files 181-226):
- **Home** (*Labels*): freezer, leftovers, two spice jars, moving box, fragile, cable flag, plant marker, seed packet,
  Wi-Fi card.
- **Journal**: habit, mood, month and water trackers, my day, decorative strips, bookmark, reading log.
- **Books and school**: bookplate, exercise book, if found please return, great job, reward card.
- **Homemade gifts**: handmade by, homemade treats, mix in a jar, candle or soap, recipe card.
- **Notes and plans**: while you were out, lunch box note, important flag, emergency numbers, week plan, chore chart.
- **Coupons & tickets**: good for..., three love coupons, movie night, raffle, admit one, party invitation.
- **Games**: tic-tac-toe, road trip bingo, colouring strip, treasure hunt, fortune message, secret code, categories game.

The Wi-Fi card is text to read and type, not a QR code. Thermal prints fade and the sticker's glue may not like cold or
damp, so try one before labelling a whole freezer, and don't use them for anything that must last for years.

## Envelope seals and stamps
Made for self-adhesive paper. Two different things, each with its own chip:
- **Envelope seals** (*Sellos de sobre*) go on the **back**, over the tip of the flap: round, about 37 mm, plus four
  mini seals (about 20 mm) and a band that wraps around the envelope. Wax-style, monograms, one or more for every
  theme of the gallery, and a wizard-school set (owl post, crest, potion, castle, ...).
- **Stamps** (*Estampillas*) go on the **front**, top right: perforated edge, 33 x 42 mm, with a made-up value ("1 hug")
  and post office, plus four mini stamps, a blank one to draw in, and two postmarks to stick half over a stamp.

Seals and stamps with a theme also show under it (Christmas, Food, Love, ...). `ipreent template --category seals`
lists them.

**The stamps are play stamps, not postage.** Use them on letters you hand over, or inside the envelope. On mail that goes
through a post office they can get it refused: the US rules have said so
([2010 edition](https://pe.usps.com/Archive/PDF/DMMArchive20100607/604.pdf)) and allow seals on the side without the
address if they don't look like stamps or show a value
([2014 edition](https://pe.usps.com/Archive/HTML/DMMArchive20140728/604.htm)). The current US text and Correos de Chile's
rules weren't checked.

Paper tips:
- **Black is the only ink, so the paper is the colour.** Outline seals look like coloured stickers; the wax ones
  (`wax-heart`, `wax-monogram`, `christmas-wax`, `wizard-wax`) turn round: the drawing takes the paper's colour.
- Try one print at normal darkness first; coloured and sticker coatings can need one step more. The wax seals are about
  half black: if they come out streaky, let the printer cool and charge it.
- Cut just outside the edge. Scalloped, zigzag and wax edges hide a wobbly cut better than a plain circle.
- Thermal prints fade with light, heat, solvents and some glues. Don't put clear tape over them; don't laminate.

## How it works
A template is an ordinary SVG file. The art is drawn by **resvg** on PCs (`resvg_py`) and **AndroidSVG** on
Android; the text is drawn by iPreent itself, not by the SVG, so it can:
- **shrink to fit**: each box tries font sizes from its `ip:size` down to `ip:min` and uses the largest at which the
  wrapped text fits;
- **grow the design**: if the text still doesn't fit at the smallest size and the box crosses the template's
  `ip:stretch` row, that pixel row is repeated to make the design taller (lists, frames, notes); boxes below it
  move down;
- use the **bundled fonts** (Fredoka for "round", Pacifico for "script"; SIL Open Font License) and fall back to
  the system's emoji and symbol fonts.

Everything prints sharp (threshold, no dithering): line art and text stay crisp on thermal paper.

Code: `ipreent/templates.py` ↔ `android/.../Templates.kt` (layout, same test cases) and `TemplateArt.kt`
(drawing). The built-in SVGs are in `ipreent/templates/` and, identical, in `android/app/src/main/assets/templates/`
(`tests/test_templates.py` checks they match; copy both when you change one).

## Making your own
Draw at **384 units wide** (the 58 mm paper is 384 dots), any height, in black and white. Inkscape keeps the
extra attributes. Then add the iPreent namespace and mark the text boxes with invisible rectangles:

```xml
<svg xmlns="http://www.w3.org/2000/svg" xmlns:ip="urn:ipreent:template"
     viewBox="0 0 384 300" width="384" height="300"
     ip:name="Big heart" ip:category="love" ip:stretch="150">
  <path d="..." fill="none" stroke="#000" stroke-width="6"/>        <!-- the art -->
  <rect ip:field="message" ip:label="Message" ip:default="You make my heart smile"
        ip:font="script" ip:size="42" ip:min="16"
        x="92" y="104" width="200" height="120" fill="none"/>         <!-- a text box -->
</svg>
```

| On the root `<svg>` | |
|---|---|
| `ip:name` | Name in the gallery (default: from the file name). |
| `ip:category` | `love`, `frames`, `lists`, `notes`, `journal`, `party`, `food`, `labels`, `coupons`, `games`, `seals`, `stamps`, `christmas` or `holidays` (your own files always show under Mine). Several, separated by spaces, put it under each: `christmas seals`. The first is the main one: only that category moves to the front in season. |
| `ip:tags` | Optional: words people may search for that aren't in the name, separated by spaces, in any language written with Latin letters: `garden pot jardín maceta`. Nobody sees them. |
| `ip:season` | Optional: `MM-DD..MM-DD`, inclusive, may wrap past New Year (`12-15..01-06`). In season, the template and its category come first in the galleries. |
| `ip:stretch` | Optional: y of the row to repeat when a box crossing it needs more room. Pick a row where only straight vertical lines cross (sides of a frame), not a curve. |

| On a text box (any element with `x`, `y`, `width`, `height`, usually `<rect fill="none">`) | |
|---|---|
| `ip:field` | Key of the box (required, unique). |
| `ip:label` | What the editor calls it. |
| `ip:default` | Example text shown first (`&#10;` = new line). Make it realistic: people replace it bit by bit. |
| `ip:font` | `round` (default, Fredoka), `script` (Pacifico), `sans`, `bold` (system fonts). |
| `ip:size`, `ip:min` | Largest and smallest font size in SVG units (defaults 32 and 14). Equal values = fixed size (lists). |
| `ip:align` | `center` (default), `left`, `right`. |
| `ip:valign` | `middle` (default) or `top`. |
| `ip:list` | `check` (empty box), `dot` or `heart` before every line typed: one item per line. |
| `ip:lines` | Most lines (0 = any). `1` also gives a one-line text field in the editors. |
| `ip:color` | `white` for text on a black part of the art (the name tag's top band). |

Tips for thermal paper: strokes of 3 units or more; outlines instead of large black areas (big fills use more
heat, print slower and can curl the paper); no grey (it prints as solid black or nothing).

Put the file in the config folder's `templates` (Windows `%APPDATA%\ipreent\templates`, Linux
`~/.config/ipreent/templates`, macOS `~/Library/Application Support/ipreent/templates`), use *Mine* › *Add SVG…* in the
Windows app, or *Your own SVG* on Android. An SVG without text boxes prints as a picture.

## Why it looks like this (research, 2026-11-06)
- **Gallery of previews, one tap to an editable copy filled with realistic sample text, a small curated set
  grouped into categories, a blank option beside it.** The template-gallery pattern
  ([ui-patterns.com](https://ui-patterns.com/patterns/TemplateGallery)) recommends exactly this: preview every
  template, make starting instant with example content to replace piece by piece, start small and add categories,
  and warns that a large undifferentiated gallery turns the blank-page problem into a choice problem. So: 20
  templates in 6 categories at first (37 in 8 with the holidays), thumbnails rendered with their example text, and the other tools (Text, Checklist)
  stay as the blank option.
- **Filter chips for the categories**, single-select, short nouns, horizontally scrollable
  ([CMS design system: filter chip](https://design.cms.gov/components/filter-chip); Material 3 chips work the same way).
- **What to include**: what people print on pocket thermal printers: to-do lists, journal stickers, notes,
  labels for organising, gift tags and thank-you notes
  ([Phomemo](https://phomemo.com/blogs/inspiration/how-to-create-a-to-do-list-on-a-pocket-sticker-printer),
  [Phomemo ideas](https://eu.phomemo.com/en-tw/blogs/news/what-is-a-thermal-label-printer-and-25-creative-ideas)).
  Other label-printer apps (Niimbot, Phomemo, Stikkr) also pair templates with inline text editing
  ([Stikkr](https://apps.apple.com/app/id6770170821), [Phomymo manual](https://phomymo.pages.dev/docs/manual));
  their reviews complain that the print doesn't match the screen, so here the preview is the exact 1-bit print.
- **Sharp, not dithered**: threshold is the recommended conversion for text, logos and line art on thermal
  printers; dithering is for photos
  ([Label LIVE](https://label-live-web-v2.vercel.app/guides/optimizing-thermal-print-quality),
  [Neodynamic](https://www.neodynamic.com/Products/Help/ThermalLabel14.0/api/Neodynamic.SDK.Printing.DitherMethod.html)).
- **Renderers**: resvg via `resvg_py` 0.5.0 (MIT, wheels for Windows/macOS/Linux, Python 3.10+;
  [PyPI](https://pypi.org/project/resvg-py/)) instead of CairoSVG, which needs the Cairo DLL on Windows
  ([common install problem](https://community.viktor.ai/t/no-library-called-cairo-2/343)), or Qt SVG, which only
  covers static SVG 1.2 Tiny and isn't in the command line's dependencies
  ([Qt docs](https://doc.qt.io/qtforpython-6/overviews/svgrendering.html)). Android has no built-in SVG renderer for
  files at runtime, so **AndroidSVG 1.4** (Apache 2.0; [site](https://bigbadaboom.github.io/androidsvg/download.html)).
  Text isn't left to the SVG renderers, so it looks the same on both and can shrink, wrap and stretch.
- **Holidays (2026-11-07)**: Christmas (8 designs: tree, gift tag, ornament, letter to the *Viejito Pascuero*,
  snowflake frame, countdown, stocking, wreath) and the other dates people mark in Chile: New Year, Fiestas Patrias,
  Halloween, Valentine's, Easter, Mother's Day (2nd Sunday of May), Father's Day (3rd Sunday of June), Children's
  Day (2nd Sunday of August) and Teachers' Day (16 October). No Thanksgiving: it isn't celebrated in Chile. Seasons
  end on the latest date the day can fall on. Chilean ones (Fiestas Patrias, the letter to Santa) have Spanish
  example text.
- **Food (2026-11-18)**: kawaii line art (little faces, sparkles), junk and healthy: burger, pizza, fries, hot dog
  (*completo* in the Spanish texts), donut, ice cream, avocado (*palta*), apple, broccoli, salad bowl. Uses: party
  invitations, lunch-box labels, notes. Files 90-99, after the holidays.
- **Envelope seals and stamps (2026-12-23)**: shops sell round seals at 1.5 to 2.5 inches
  ([UPrinting](https://www.uprinting.com/envelope-seals.html)); 37 mm is the 1.5 inch one and fits 48 mm of print head.
  Buyers complain that long text can't be read at that size, so most seals carry one short line. The wizard set is
  inspired by the genre: original drawings, no names, logos or quotes from any book or film.
- **Labels, journal, coupons and games (2026-12-23)**: ideas from two open-source projects, OwnYourNiimbot (570 label
  designs, 11 stars) and Printr (56 receipt blocks, 119 stars), from label and craft sites (mostly read as search
  summaries) and from Reddit through Gemini, which couldn't open the threads: no votes or dates, so those are unranked and
  unchecked. Only ideas were taken; every design was drawn from scratch. No sudoku, mazes or word searches: a fixed
  design would print the same puzzle every time.
- **Search by meaning (2026-12-23)**: with this many designs, scrolling through categories is slow. The table comes from
  [potion-multilingual-128M](https://huggingface.co/minishlab/potion-multilingual-128M) (MIT, 512 MB), which already gives
  each word fixed numbers; keeping everyday words and 64 numbers takes it to 2.8 MB, with no AI library. The words
  were chosen by how often they appear in [Tatoeba](https://tatoeba.org) sentences (CC BY 2.0 FR). Google's on-device
  alternative, [ML Kit GenAI Embeddings](https://developers.google.com/ml-kit/genai/embedding/android) (page updated
  2026-12-15), is a preview: only certain high-end phones, a Google account in a developer preview, and usage quotas.
  Measurements are in JOURNAL.md.
- **Art**: all designs were drawn for iPreent (MIT, like the code), so there are no third-party artwork licences.
