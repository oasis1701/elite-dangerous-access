# 제3자 라이선스 및 고지 사항

> **Language / 언어:** [English (THIRD-PARTY-NOTICES.md)](THIRD-PARTY-NOTICES.md) | 한국어 (현재 문서)

EliteDangerousAccess 소스 코드는 GNU General Public License v3.0 이상(`GPL-3.0-or-later`, [LICENSE](LICENSE) 참고)으로 배포됩니다. 이 문서는 소스 저장소 및 Windows x64 포터블 릴리스 패키지에 포함된 제3자 런타임, 라이브러리 및 오디오 자산의 라이선스 및 출처를 정리한 고지문입니다.

설치된 Python 패키지의 전체 원문 라이선스 및 메타데이터는 포터블 릴리스 압축 파일 안의 `python/LICENSE.txt` 및 `python/Lib/site-packages/*.dist-info/` 경로에 그대로 보존됩니다.

---

## 1. 프로젝트 소스 및 컴파일된 네이티브 도우미 (`GPL-3.0-or-later`)

Windows x64 포터블 릴리스에는 아래 두 개의 컴파일된 C++ 도우미 실행 파일이 포함됩니다.

- `native/build/elite-native-collector.exe` (`native/collector.cpp` 및 `native/build.ps1`로 빌드)
- `build/runner/desktop-helper.exe` (`runner/desktop.cpp` 및 `runner/build.ps1`로 빌드)

두 실행 파일 모두 MSVC 및 Windows SDK 헤더만 사용하여 정적 CRT(`/MT`) 옵션으로 빌드되며, 제3자 C++ 라이브러리를 링크하지 않습니다.

**대응 소스 코드 안내 (GPLv3 제6조 (d)항):** 두 실행 파일의 완전한 대응 소스 코드와 빌드 스크립트는 해당 릴리스 태그 기준으로 https://github.com/sheldon-im/elite-dangerous-access 에서 공개적으로 내려받을 수 있습니다.

---

## 2. 동봉된 Python 패키지 (`uv.lock` 기준 포터블 릴리스 포함)

포터블 릴리스는 `uv.lock`에 고정된 운영 의존성 패키지를 `python/Lib/site-packages/`에 설치합니다.

1. **prismatoid (0.18.4)** — `MPL-2.0` (Mozilla Public License 2.0, GPLv3 호환)
   - 작성자: Ethin Probst
   - 원본 소스: https://github.com/ethindp/prism 및 https://pypi.org/project/prismatoid/
   - 역할: 기본 스크린 리더 음성 출력 백엔드 (`prism.dll`, `_prism_cffi.pyd`).
   - `prismatoid-0.18.4.dist-info/licenses/NOTICE`에 기록된 내부 제3자 구성 요소:
     - `simdutf` (Apache-2.0)
     - NVDA Controller Client RPC IDL 및 스텁 (저작권자 허가로 MPL-2.0 재라이선스, 기존 LGPL-2.1 고지 유지)
     - `Moderncom` (MIT, HHD Software Ltd)
     - `dr_wav` (Unlicense)
     - `concurrentqueue` (BSD-2-Clause 및 zlib semaphore)
     - `{fmt}` (MIT)
     - `Google Highway` (Apache-2.0 / BSD-3-Clause / CC0-1.0)
     - `NVGT` 수학 유틸리티 (zlib)

2. **wxPython (4.3.2)** — `LGPL-2.0-or-later WITH WxWindows-exception-3.1` (wxWindows Library Licence 3.1)
   - 원본 소스: https://github.com/wxWidgets/Phoenix 및 https://github.com/wxWidgets/wxWidgets
   - 역할: 접근 가능한 데스크톱 런처 GUI.
   - Windows 휠(`wx/`)에 함께 포함된 구성 요소:
     - `wx/libcairo-2.dll` (Cairo 그래픽 라이브러리): `LGPL-2.1-only OR MPL-1.1`, 원본 소스 https://www.cairographics.org/ 및 https://gitlab.freedesktop.org/cairo/cairo
     - `wx/WebView2Loader.dll` (Microsoft Edge WebView2 SDK): `BSD-3-Clause`, Microsoft Corporation, https://developer.microsoft.com/en-us/microsoft-edge/webview2/
     - `wx/lib/pubsub`: BSD Simple License
     - `wx/svg/_nanosvg`: zlib License

3. **synthizer (0.12.6)** — The Unlicense (퍼블릭 도메인)
   - 원본 소스: https://synthizer.github.io 및 https://github.com/synthizer/synthizer
   - 역할: 3D HRTF 공간 음향 엔진 (`synthizer.cp311-win_amd64.pyd`).

4. **numpy (2.4.6)** — `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`
   - 원본 소스: https://github.com/numpy/numpy
   - 역할: `wxPython`의 전이 의존성.
   - Windows 휠(`numpy.libs/`)에 함께 포함된 라이브러리:
     - `libscipy_openblas64_*.dll`: OpenBLAS (`BSD-3-Clause`, https://github.com/OpenMathLib/OpenBLAS/), LAPACK (`BSD-3-Clause-Open-MPI`), GCC / `libgfortran` 런타임 (`GPL-3.0-or-later WITH GCC-exception-3.1`, https://gcc.gnu.org/)
     - `msvcp140-*.dll`: Microsoft Visual C++ Runtime 재배포 라이브러리

5. **cffi (2.1.1)** — `MIT-0`
   - 원본 소스: https://github.com/python-cffi/cffi
   - 역할: `prismatoid`의 외부 함수 인터페이스 런타임 의존성.

6. **pycparser (3.12)** — `BSD-3-Clause` (`Copyright (c) 2008-2027, Eli Bendersky`)
   - 원본 소스: https://github.com/eliben/pycparser
   - 역할: `cffi`의 C 파서 의존성.

---

## 3. 동봉된 독립형 Python 런타임 (포터블 릴리스 전용)

- **CPython 3.11** (`python-build-standalone` 빌드, `uv`로 배포) — `PSF-2.0` (Python Software Foundation License 2.0). 전체 라이선스 원문과 표준 라이브러리의 제3자 고지는 `python/LICENSE.txt`에 포함되어 있습니다.
  - 원본 소스: https://www.python.org/ 및 https://github.com/astral-sh/python-build-standalone
- `python/` 및 `python/DLLs/`에 포함된 네이티브 런타임 라이브러리:
  - `libcrypto-3-x64.dll`, `libssl-3-x64.dll` (OpenSSL 3) — `Apache-2.0`, https://www.openssl.org/
  - `libffi-8.dll` (libffi) — `MIT`, https://github.com/libffi/libffi
  - `sqlite3.dll` (SQLite) — 퍼블릭 도메인, https://www.sqlite.org/
  - `vcruntime140.dll`, `vcruntime140_1.dll` — Microsoft Visual C++ Runtime 재배포 라이브러리
- 사용하지 않는 Tcl/Tk 구성 요소(`tcl/`, `tkinter/`, `tcl86t.dll`, `tk86t.dll`, `_tkinter.pyd`)는 포터블 릴리스에서 제외됩니다.

---

## 4. 동봉된 사운드스케이프 오디오 자산

`src/elite_access/assets/soundscape/`의 `.wav` 오디오 파일 중 4종(`hazard_star_loop.wav`, `planet_body_loop.wav`, `normal_obstacle_loop.wav`, `collision_impact.wav`)은 **elevenlabs.io**의 ElevenLabs Sound Effects(`eleven_text_to_sound_v3`)로 생성되었습니다. 나머지 `path_clear_chime.wav`는 이 프로젝트에서 직접 합성했으며 저장소 자체 라이선스를 따릅니다.

이 4종의 오디오 파일은 저장소의 `GPL-3.0-or-later` 소스 코드 라이선스에서 제외되며, ElevenLabs의 비상업적 출처 표기 조건이 적용됩니다. 사용자는 언제든지 원하는 `.wav` 파일로 자유롭게 교체할 수 있습니다. 자세한 내용은 [src/elite_access/assets/soundscape/ATTRIBUTION.md](src/elite_access/assets/soundscape/ATTRIBUTION.md)를 참고하세요.

---

## 5. 선택적 레거시 NVDA Controller Client (`vendor/nvda-controller/`)

- **라이선스:** `LGPL-2.1` (Copyright NV Access Limited and contributors)
- **동봉 여부:** 현재 기본 음성 출력 백엔드는 Prism(`prismatoid`)이므로 `nvdaControllerClient.dll` 및 NVDA 소스 아카이브는 저장소와 기본 포터블 릴리스에 포함되지 않습니다.
- 레거시 폴백 용도로 공식 x64 컨트롤러 클라이언트 DLL을 직접 내려받아 배치하려는 경우, 공식 바이너리·전체 대응 소스 다운로드 주소와 SHA-256 검증 해시를 [vendor/nvda-controller/NOTICE.md](vendor/nvda-controller/NOTICE.md) 및 [vendor/nvda-controller/LICENSE.txt](vendor/nvda-controller/LICENSE.txt)에서 확인할 수 있습니다.
