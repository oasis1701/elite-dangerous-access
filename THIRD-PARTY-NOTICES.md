# Third-Party Notices

> **Language / 언어:** English (default) | [한국어 (THIRD-PARTY-NOTICES-kr.md)](THIRD-PARTY-NOTICES-kr.md)

EliteDangerousAccess source code is licensed under the GNU General Public License v3.0 or later (`GPL-3.0-or-later`; see [LICENSE](LICENSE)). This document lists the third-party runtimes, libraries, and audio assets included in the source repository and the Windows x64 portable release packages.

Full upstream license texts and package metadata for installed Python wheels are preserved inside portable release archives under `python/LICENSE.txt` and `python/Lib/site-packages/*.dist-info/`.

---

## 1. Project Source and Compiled Native Helpers (`GPL-3.0-or-later`)

Portable Windows x64 releases include two compiled C++ helper executables:

- `native/build/elite-native-collector.exe` (built from `native/collector.cpp` via `native/build.ps1`)
- `build/runner/desktop-helper.exe` (built from `runner/desktop.cpp` via `runner/build.ps1`)

Both helpers are compiled with MSVC and Windows SDK headers only using the static CRT (`/MT`). No third-party C++ libraries are linked.

**Corresponding Source (GPLv3 Section 6(d)):** Complete corresponding source code and build scripts for both executables are publicly available under the matching release tag at https://github.com/sheldon-im/elite-dangerous-access.

---

## 2. Bundled Python Packages (Installed in Portable Releases from `uv.lock`)

Portable releases install the exact locked production dependencies from `uv.lock` into `python/Lib/site-packages/`.

1. **prismatoid (0.18.4)** — `MPL-2.0` (Mozilla Public License 2.0; compatible with GPLv3)
   - Author: Ethin Probst
   - Upstream source: https://github.com/ethindp/prism and https://pypi.org/project/prismatoid/
   - Role: Default screen-reader speech backend (`prism.dll` and `_prism_cffi.pyd`).
   - Upstream third-party components documented in `prismatoid-0.18.4.dist-info/licenses/NOTICE`:
     - `simdutf` (Apache-2.0)
     - NVDA Controller Client RPC IDL and stubs (relicensed to MPL-2.0 with copyright holder permission; original LGPL-2.1 notice retained)
     - `Moderncom` (MIT, HHD Software Ltd)
     - `dr_wav` (Unlicense)
     - `concurrentqueue` (BSD-2-Clause and zlib semaphore)
     - `{fmt}` (MIT)
     - `Google Highway` (Apache-2.0 / BSD-3-Clause / CC0-1.0)
     - `NVGT` math utilities (zlib)

2. **wxPython (4.3.2)** — `LGPL-2.0-or-later WITH WxWindows-exception-3.1` (wxWindows Library Licence 3.1)
   - Upstream source: https://github.com/wxWidgets/Phoenix and https://github.com/wxWidgets/wxWidgets
   - Role: Accessible desktop launcher interface.
   - Additional components bundled inside the Windows wheel (`wx/`):
     - `wx/libcairo-2.dll` (Cairo graphics library): `LGPL-2.1-only OR MPL-1.1`, upstream source at https://www.cairographics.org/ and https://gitlab.freedesktop.org/cairo/cairo
     - `wx/WebView2Loader.dll` (Microsoft Edge WebView2 SDK): `BSD-3-Clause`, Microsoft Corporation, https://developer.microsoft.com/en-us/microsoft-edge/webview2/
     - `wx/lib/pubsub`: BSD Simple License
     - `wx/svg/_nanosvg`: zlib License

3. **synthizer (0.12.6)** — The Unlicense (public domain)
   - Upstream source: https://synthizer.github.io and https://github.com/synthizer/synthizer
   - Role: 3D HRTF spatial audio engine (`synthizer.cp311-win_amd64.pyd`).

4. **numpy (2.4.6)** — `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`
   - Upstream source: https://github.com/numpy/numpy
   - Role: Transitive dependency of `wxPython`.
   - Additional libraries bundled inside the Windows wheel (`numpy.libs/`):
     - `libscipy_openblas64_*.dll`: OpenBLAS (`BSD-3-Clause`, https://github.com/OpenMathLib/OpenBLAS/), LAPACK (`BSD-3-Clause-Open-MPI`), and GCC / `libgfortran` runtime (`GPL-3.0-or-later WITH GCC-exception-3.1`, https://gcc.gnu.org/)
     - `msvcp140-*.dll`: Microsoft Visual C++ Runtime redistributable library

5. **cffi (2.1.1)** — `MIT-0`
   - Upstream source: https://github.com/python-cffi/cffi
   - Role: Foreign function interface runtime dependency of `prismatoid`.

6. **pycparser (3.12)** — `BSD-3-Clause` (`Copyright (c) 2008-2027, Eli Bendersky`)
   - Upstream source: https://github.com/eliben/pycparser
   - Role: C parser dependency of `cffi`.

---

## 3. Bundled Standalone Python Runtime (Portable Releases Only)

- **CPython 3.11** (built via `python-build-standalone` and provisioned with `uv`) — `PSF-2.0` (Python Software Foundation License 2.0). Full license text and standard-library third-party attributions are included in `python/LICENSE.txt`.
  - Upstream sources: https://www.python.org/ and https://github.com/astral-sh/python-build-standalone
- Native runtime libraries bundled under `python/` and `python/DLLs/`:
  - `libcrypto-3-x64.dll` and `libssl-3-x64.dll` (OpenSSL 3) — `Apache-2.0`, https://www.openssl.org/
  - `libffi-8.dll` (libffi) — `MIT`, https://github.com/libffi/libffi
  - `sqlite3.dll` (SQLite) — Public Domain, https://www.sqlite.org/
  - `vcruntime140.dll` and `vcruntime140_1.dll` — Microsoft Visual C++ Runtime redistributable libraries
- Unused Tcl/Tk components (`tcl/`, `tkinter/`, `tcl86t.dll`, `tk86t.dll`, `_tkinter.pyd`) are excluded from portable release packages.

---

## 4. Bundled Soundscape Audio Assets

Four of the `.wav` audio assets under `src/elite_access/assets/soundscape/` (`hazard_star_loop.wav`, `planet_body_loop.wav`, `normal_obstacle_loop.wav`, and `collision_impact.wav`) were generated using ElevenLabs Sound Effects (`eleven_text_to_sound_v3`) at **elevenlabs.io**. The fifth, `path_clear_chime.wav`, was synthesised for this project and is covered by the repository's own license.

These four audio files are excluded from the repository's `GPL-3.0-or-later` source-code license and remain subject to ElevenLabs' non-commercial attribution terms. Players and contributors may replace them with their own `.wav` files at any time. See [src/elite_access/assets/soundscape/ATTRIBUTION.md](src/elite_access/assets/soundscape/ATTRIBUTION.md).

---

## 5. Optional Legacy NVDA Controller Client (`vendor/nvda-controller/`)

- **License:** `LGPL-2.1` (Copyright NV Access Limited and contributors)
- **Bundling status:** Neither `nvdaControllerClient.dll` nor the NVDA source archive is bundled in this repository or in default portable releases. Prism (`prismatoid`) is the active speech backend.
- Players who manually install an official x64 NVDA controller client DLL for legacy fallback can find official binary and complete corresponding source download URLs, along with SHA-256 verification hashes, in [vendor/nvda-controller/NOTICE.md](vendor/nvda-controller/NOTICE.md) and [vendor/nvda-controller/LICENSE.txt](vendor/nvda-controller/LICENSE.txt).
