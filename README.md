# draw.io Live

사람과 AI가 같은 draw.io 캔버스를 보고 함께 그리는 로컬 MCP 서버입니다. 브라우저에서 도형을 옮기면 에이전트가 저장 전 변경을 읽을 수 있고, 에이전트가 연결선을 추가하면 같은 탭에 표시됩니다.

호스트에서 여러 MCP 클라이언트가 하나의 캔버스를 공유합니다. 편집기는 `embed.diagrams.net`에서 불러오므로 브라우저에 인터넷 연결이 필요합니다.

## 소스에서 설치

Git과 Python 3.11 이상이 필요합니다. Windows PowerShell에서 다음을 실행합니다.

```powershell
git clone https://github.com/notforsaleyo/darw-io-live.git
Set-Location darw-io-live
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
(Resolve-Path .\.venv\Scripts\drawio-live.exe).Path
```

마지막 줄에서 출력된 **절대 경로**를 MCP 클라이언트에 등록합니다. 이름은 `drawio-live`, 전송 방식은 `stdio`이며 인자는 비워 둡니다. macOS와 Linux에서는 가상환경의 `.venv/bin/python`으로 설치하고 `.venv/bin/drawio-live`를 등록합니다.

## 캔버스 열기

에이전트에게 “빈 캔버스를 열고 접속 주소를 알려줘” 또는 “이 프로젝트의 `flow.drawio`를 열어줘”라고 요청하세요. `url`을 브라우저에서 열면 함께 편집할 수 있습니다. Windows에서는 설치 후 `Open.cmd`로도 열 수 있습니다.

| 도구 | 기능 |
| --- | --- |
| `open_board` | 지정한 파일을 엽니다. 경로를 생략하면 현재 캔버스에 연결하며, 처음에는 빈 캔버스로 시작합니다. |
| `read_board` | 브라우저에서 편집한 내용을 포함해 도형과 연결 또는 전체 XML을 읽습니다. |
| `edit_board` | 도형과 연결을 추가·수정·삭제하거나 전체 XML을 교체합니다. |
| `save_board` | 지정한 경로에 저장합니다. 경로를 생략하면 현재 연결된 파일에 저장합니다. |
| `preview_board` | 열려 있는 브라우저 탭에서 현재 페이지를 PNG로 받아 에이전트에 전달합니다. |

저장하기 전의 변경 사항은 서버 메모리에만 남습니다. 브라우저를 닫아도 서버는 계속 실행되며, 서버를 종료하면 저장하지 않은 변경 사항이 사라집니다.

처음 저장할 때 에이전트에 호스트의 `.drawio` 경로를 지정합니다. 상대 경로는 MCP 프로세스의 작업 폴더를 기준으로 해석합니다. 브라우저의 **저장**은 호스트에 연결된 파일을 갱신하고 **사본 다운로드**는 브라우저가 실행 중인 기기에 사본을 만듭니다.

## 다른 기기에서 접속하기 (선택)

AI와 MCP는 호스트에서 실행하고, 같은 Tailscale 네트워크의 다른 기기에서 브라우저로 접속할 수 있습니다. 이 기능을 쓰지 않으면 별도 설정이 필요 없습니다.

1. Windows에서는 `%LOCALAPPDATA%\DrawioLive\settings.json`, macOS와 Linux에서는 `~/.config/drawio-live/settings.json`에 아래 설정을 작성합니다. `host`와 `login`은 호스트의 전체 Tailscale DNS 이름과 접속을 허용할 계정으로 바꿉니다.
2. 호스트에서 [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)를 설정할 때 HTTPS 루트 경로(`/`)로 들어오는 요청을 **게스트용 편집기 `http://127.0.0.1:41875`로 전달**합니다. `41874`는 호스트의 MCP가 파일을 열고 저장하는 데 사용하는 전용 포트입니다. Tailscale Serve의 전달 대상으로 `41874`를 지정하지 마세요.
3. 설정을 적용한 뒤 편집기 서버를 시작하고 `open_board`가 반환하는 `guest_url`을 다른 기기에서 엽니다.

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

허용된 게스트는 그림을 편집하고 연결된 호스트 파일에 저장할 수 있습니다. 호스트의 파일 경로는 MCP에서만 지정할 수 있습니다. 실제 접속 설정은 저장소 밖에 보관하세요.

## 테스트

설치 후 저장소 루트에서 실행합니다. 브라우저 동기화 테스트에는 Node.js가 필요합니다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node tests/sync.test.cjs
```
