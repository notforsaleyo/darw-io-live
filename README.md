# draw.io Live

draw.io Live는 사람과 AI 에이전트가 같은 캔버스에서 함께 그림을 그릴 수 있는 로컬 MCP 서버입니다.

브라우저에서 도형 두 개를 그리고 각각 ‘시작’과 ‘완료’라고 적어 보세요. 에이전트에게 “시작에서 완료로 화살표를 그려 줘”라고 요청하면 열어 둔 탭에 화살표가 나타납니다. 중간에 파일을 저장하거나 다시 열 필요가 없습니다.

## 설치

AI 에이전트를 실행하는 컴퓨터(호스트)에 Git과 Python 3.11 이상이 필요합니다. 브라우저에서 `embed.diagrams.net`의 편집기를 불러오려면 인터넷 연결이 필요합니다.

호스트의 운영체제에 맞는 명령을 실행하세요. 마지막 명령은 MCP 클라이언트에 등록할 실행 파일의 절대 경로를 출력합니다.

### Windows (PowerShell)

```powershell
git clone https://github.com/notforsaleyo/darw-io-live.git
Set-Location darw-io-live
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
(Resolve-Path .\.venv\Scripts\drawio-live.exe).Path
```

### macOS 및 Linux

```sh
git clone https://github.com/notforsaleyo/darw-io-live.git
cd darw-io-live
python3 -m venv .venv
.venv/bin/python -m pip install .
echo "$PWD/.venv/bin/drawio-live"
```

### MCP 클라이언트에 등록하기

| 설정 항목 | 입력할 값 |
| --- | --- |
| 서버 이름 | `drawio-live` |
| 전송 방식 | `stdio` |
| 실행 명령 | 위에서 확인한 실행 파일의 절대 경로 |
| 실행 인자 | 비워 두세요. |

## 함께 편집하기

에이전트에게 “draw.io 편집기를 열고 접속 주소를 알려 줘”라고 요청하세요. 호스트의 브라우저에서 에이전트가 알려 준 주소(`url`)를 열면 됩니다. Windows에서는 설치 폴더의 `Open.cmd`를 실행해도 됩니다.

처음에는 빈 캔버스가 열립니다. 기존 그림을 보려면 에이전트에게 “이 프로젝트의 `flow.drawio`를 열어 줘”라고 요청하세요. 하나의 서버에 연결된 브라우저와 MCP 클라이언트는 캔버스를 공유합니다. 다른 파일을 열면 접속 중인 모든 브라우저에 그 파일이 표시됩니다.

### 저장과 다운로드

새 그림을 열면 왼쪽 위에 **제목 없음**이 표시됩니다. 에이전트에게 “이 그림을 `flow.drawio`로 저장해 줘”라고 요청하면 호스트에 파일이 생기고 **저장** 버튼이 활성화됩니다. 상대 경로는 MCP 서버의 작업 폴더를 기준으로 합니다.

| 버튼 | 동작 |
| --- | --- |
| **저장** | 다른 기기에서 눌러도 호스트의 원본 파일에 저장됩니다. |
| **사본 다운로드** | 브라우저를 연 기기에 `.drawio` 파일을 내려받습니다. 호스트의 원본은 바뀌지 않습니다. |

저장하지 않은 내용은 편집기 서버의 메모리에만 남습니다. 탭을 닫아도 서버가 실행 중이면 다시 접속해 작업을 이어갈 수 있습니다. **서버를 종료하면 저장하지 않은 내용은 사라집니다.**

## 다른 기기에서 접속하기 (선택)

호스트와 같은 Tailscale 네트워크에 있는 다른 기기(게스트)에서도 그림을 편집할 수 있습니다. AI 에이전트와 MCP 서버는 호스트에서만 실행하고, 게스트에서는 브라우저로 접속합니다. 호스트에서만 작업한다면 Tailscale 설정은 필요 없습니다.

### 1. 접속을 허용할 계정 지정하기

호스트의 운영체제에 맞는 경로에 `settings.json`을 만드세요. 필요한 경우 상위 폴더도 함께 만드세요.

| 운영체제 | 설정 파일 경로 |
| --- | --- |
| Windows | `%LOCALAPPDATA%\DrawioLive\settings.json` |
| macOS 및 Linux | `~/.config/drawio-live/settings.json` |

아래 예시에서 `host`와 `login`을 바꾼 뒤 `settings.json`에 저장하세요.

- `host`는 호스트의 전체 Tailscale DNS 이름입니다.
- `login`은 게스트 기기에서 Tailscale에 로그인할 때 사용하는 계정명입니다.

```json
{
  "tailnet": {
    "host": "myhost.example.ts.net",
    "scheme": "https",
    "port": 41875,
    "login": "owner@example.invalid"
  }
}
```

이 계정으로 접속하면 호스트의 원본 파일에 변경 사항을 저장할 수 있습니다. 게스트 브라우저에서는 호스트의 파일 경로를 직접 지정할 수 없습니다. 실제 계정 정보가 담긴 설정 파일은 저장소 밖에 보관하세요.

### 2. 호스트에서 Tailscale Serve 설정하기

[Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)에서 HTTPS 루트 경로(`/`)로 들어오는 요청을 `http://127.0.0.1:41875`로 전달하도록 설정하세요.

| 포트 | 용도 | Tailscale Serve 설정 |
| --- | --- | --- |
| `41875` | 게스트의 브라우저에서 그림을 보고 편집할 때 사용합니다. | 이 포트로 요청을 전달하세요. |
| `41874` | 호스트의 MCP가 파일을 열고 저장할 때 사용합니다. | 이 포트로 요청을 전달하지 마세요. |

### 3. 게스트 기기에서 편집기 열기

편집기 서버는 시작할 때 설정 파일을 읽습니다. 이미 실행 중이라면 작업을 저장한 뒤 서버를 다시 시작하세요.
에이전트에게 “Tailscale로 접속할 주소를 알려 줘”라고 요청하세요. 게스트 기기의 브라우저에 에이전트가 알려 준 주소(`guest_url`)를 입력하세요.

## MCP 도구

| 도구 | 기능 |
| --- | --- |
| `open_board` | 지정한 `.drawio` 파일을 엽니다. 경로를 생략하면 현재 캔버스의 접속 주소를 알려 줍니다. |
| `read_board` | 도형과 연결선 목록 또는 그림 전체의 XML을 읽습니다. 저장하지 않은 변경 사항도 포함됩니다. |
| `edit_board` | 도형과 연결선을 추가·수정·삭제합니다. 그림 전체를 새 XML로 교체할 수도 있습니다. |
| `save_board` | 지정한 경로에 그림을 저장합니다. 경로를 생략하면 현재 파일에 저장합니다. |
| `preview_board` | 현재 보고 있는 그림을 PNG 이미지로 가져옵니다. 편집기 탭이 열려 있어야 합니다. |

## 테스트

설치 후 저장소 최상위 폴더에서 다음 명령을 실행하세요. 브라우저 동기화 테스트에는 Node.js가 필요합니다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node tests/sync.test.cjs
```

macOS와 Linux에서는 첫 번째 명령의 `.\.venv\Scripts\python.exe`를 `.venv/bin/python`으로 바꾸세요.
