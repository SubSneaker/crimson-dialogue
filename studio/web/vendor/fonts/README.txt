Fonts bundled with CDBanter Studio (served from this folder; nothing is loaded from the internet).

All three are under the SIL Open Font License 1.1 (the OFL-*.txt files next to them).
The files are the variable "wght" builds from the Fontsource npm packages, split by character set:

  Source Sans 3     @fontsource-variable/source-sans-3 5.2.9    Copyright 2010-2020 Adobe, with Reserved Font Name 'Source'
                    latin, latin-ext, cyrillic; upright and italic          -> the page's text
  Crimson Pro       @fontsource-variable/crimson-pro 5.2.8      Copyright 2018 The Crimson Pro Project Authors
                    latin, latin-ext; upright and italic                    -> titles and the spoken lines
  Source Code Pro   @fontsource-variable/source-code-pro 5.2.7  Copyright 2010-2020 Adobe, with Reserved Font Name 'Source'
                    latin, latin-ext; upright                               -> ids and keys

Other scripts (Arabic, Chinese, Japanese, Korean...) fall back to the system fonts.
