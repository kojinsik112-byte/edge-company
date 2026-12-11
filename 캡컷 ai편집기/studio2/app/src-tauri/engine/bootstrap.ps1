# 엣지 스튜디오 편집 엔진 준비 — 임베디드 파이썬을 받아 패키지를 설치한다 (첫 실행 1회).
# 진행 상황은 <Target>\status.json 에 쓰고, 앱이 읽어 화면에 보여준다. 자세한 기록은 <Target>\bootstrap.log.
#
# 윈도우 PowerShell 5.1 에서 조심할 것(전부 실제로 겪은 것):
#  - $ErrorActionPreference='Stop' 상태에서 외부 프로그램(pip)의 stderr 를 2>&1 로 받으면 첫 경고 한 줄이 치명 오류가 된다
#    → 기본은 'Continue', 종료코드($LASTEXITCODE)로 직접 판정. 웹 요청 같은 cmdlet 만 -ErrorAction Stop.
#  - 진행 막대($ProgressPreference)가 켜져 있으면 Invoke-WebRequest 가 10배 이상 느리다 → 끈다.
#  - 앱이 \\?\C:\... 확장 경로를 넘기면 Join-Path 가 "drive 인수가 null" 로 죽는다 → 접두어를 뗀다.
param(
  [Parameter(Mandatory = $true)][string]$Target,     # 예: %LOCALAPPDATA%\EdgeStudio\engine
  [string]$Resources = ''                            # requirements-*.txt 가 있는 폴더 (기본: 이 스크립트 옆)
)
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

function Plain-Path([string]$p) {
  if (-not $p) { return $p }
  if ($p.StartsWith('\\?\UNC\')) { return '\\' + $p.Substring(8) }
  if ($p.StartsWith('\\?\'))     { return $p.Substring(4) }
  return $p
}
$Target = Plain-Path $Target
$Resources = Plain-Path $Resources
if (-not $Resources) {
  $Resources = if ($PSCommandPath) { Split-Path -Parent $PSCommandPath }
               elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path }
               else { (Get-Location).Path }
}
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

# 앱이 숨긴 창으로 띄우면 현재 폴더가 없거나 접근 불가일 수 있어 — 항상 설치 폴더를 현재 폴더로
New-Item -ItemType Directory -Force -Path $Target | Out-Null
Set-Location -LiteralPath $Target
$Trace = Join-Path $Target 'bootstrap.log'
function Write-Trace([string]$line) { try { Add-Content -LiteralPath $Trace -Value ((Get-Date).ToString('s') + ' ' + $line) -Encoding UTF8 } catch { } }

$PyVer = '3.12.10'
$PyZip = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"
$GetPip = 'https://bootstrap.pypa.io/get-pip.py'
$Status = Join-Path $Target 'status.json'
$PyDir = Join-Path $Target 'python'
$Py = Join-Path $PyDir 'python.exe'
$Log = Join-Path $Target 'install.log'

function Write-Status([string]$step, [int]$pct, [string]$msg, [bool]$done = $false, [string]$err = '') {
  Write-Trace "$step $pct% $msg $err"
  $o = @{ step = $step; pct = $pct; msg = $msg; done = $done; error = $err; at = (Get-Date).ToString('s') }
  [IO.File]::WriteAllText($Status, ($o | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
}

# 사람 말 오류 문구 — PowerShell 원문은 bootstrap.log 에만 남긴다
function Friendly-Error([string]$raw) {
  if ($raw -match 'drive|경로|path') { return '설치 경로를 읽지 못했어요. 앱을 다시 설치하거나, 사용자 폴더 이름에 특수문자가 없는지 확인해 주세요.' }
  if ($raw -match 'remote name could not be resolved|원격 이름|could not be resolved|No such host|시간 초과|timed out|연결|connection') { return '인터넷 연결이 끊겼거나 python.org 접속이 막혀 있어요. 연결을 확인하고 다시 시도해 주세요.' }
  if ($raw -match '403|407|프록시|proxy') { return '회사 네트워크(프록시)가 내려받기를 막고 있어요. 다른 네트워크에서 한 번만 준비하면 돼요.' }
  if ($raw -match 'disk|space|공간|디스크') { return '저장 공간이 부족해요. 3GB 이상 비우고 다시 시도해 주세요.' }
  if ($raw -match 'denied|거부|권한|Access') { return '폴더 쓰기 권한이 없어요. 백신 프로그램이 막고 있는지 확인해 주세요.' }
  if ($raw -match 'pip') { return '패키지 설치에 실패했어요. 인터넷 연결을 확인하고 다시 시도해 주세요. (install.log 에 기록)' }
  return '준비 중 문제가 생겼어요. 다시 시도해 주세요. (bootstrap.log 에 기록)'
}

# 외부 프로그램 실행 — 출력은 로그 파일로, 성공 여부는 종료코드로. stderr 경고가 스크립트를 멈추지 못하게 한다.
function Run-Native([string]$exe, [string[]]$argv, [string]$logPath, [scriptblock]$onLine) {
  $psi = New-Object Diagnostics.ProcessStartInfo
  $psi.FileName = $exe
  $psi.Arguments = ($argv | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' '
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $psi.WorkingDirectory = $Target
  $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
  $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
  $p = [Diagnostics.Process]::Start($psi)
  $errTask = $p.StandardError.ReadToEndAsync()
  while (-not $p.StandardOutput.EndOfStream) {
    $line = $p.StandardOutput.ReadLine()
    if ($logPath) { Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8 }
    if ($onLine) { & $onLine $line }
  }
  $p.WaitForExit()
  $errText = $errTask.Result
  if ($logPath -and $errText) { Add-Content -LiteralPath $logPath -Value $errText -Encoding UTF8 }
  return $p.ExitCode
}

try {
  Write-Status 'python' 2 '파이썬 런타임을 내려받고 있어요'
  $zip = Join-Path $Target 'python-embed.zip'
  if (-not (Test-Path -LiteralPath $Py)) {
    Invoke-WebRequest -Uri $PyZip -OutFile $zip -UseBasicParsing -ErrorAction Stop
    Write-Status 'python' 8 '파이썬 런타임을 푸는 중이에요'
    if (Test-Path -LiteralPath $PyDir) { Remove-Item -LiteralPath $PyDir -Recurse -Force }
    Expand-Archive -LiteralPath $zip -DestinationPath $PyDir -Force -ErrorAction Stop
    Remove-Item -LiteralPath $zip -Force
  }
  if (-not (Test-Path -LiteralPath $Py)) { throw 'python.exe 가 풀리지 않았어요' }
  # 임베디드 파이썬은 site-packages 를 끄고 나온다 → ._pth 에서 'import site' 를 켠다
  $pth = Get-ChildItem -LiteralPath $PyDir -Filter 'python*._pth' | Select-Object -First 1
  if ($pth) {
    $txt = Get-Content -LiteralPath $pth.FullName -Raw
    $txt = $txt -replace '#\s*import site', 'import site'
    if ($txt -notmatch 'Lib\\site-packages') { $txt = $txt.TrimEnd() + "`r`nLib\site-packages`r`n" }
    [IO.File]::WriteAllText($pth.FullName, $txt, (New-Object Text.UTF8Encoding($false)))
  }

  Write-Status 'pip' 12 '패키지 설치 도구를 준비하고 있어요'
  if (-not (Test-Path -LiteralPath (Join-Path $PyDir 'Scripts\pip.exe'))) {
    $gp = Join-Path $Target 'get-pip.py'
    Invoke-WebRequest -Uri $GetPip -OutFile $gp -UseBasicParsing -ErrorAction Stop
    $rc = Run-Native $Py @($gp, '--no-warn-script-location') $Log $null
    Remove-Item -LiteralPath $gp -Force -ErrorAction SilentlyContinue
    if ($rc -ne 0) { throw "pip 설치 실패 (코드 $rc)" }
  }

  Write-Status 'packages' 20 '편집 엔진 패키지를 설치하고 있어요 (몇 분 걸려요)'
  $req = Join-Path $Resources 'requirements-engine.txt'
  if (-not (Test-Path -LiteralPath $req)) { throw "requirements-engine.txt 가 없어요: $req" }
  $rc = Run-Native $Py @('-m', 'pip', 'install', '--no-warn-script-location', '--disable-pip-version-check', '-r', $req) $Log {
    param($line)
    if ($line -match 'Collecting (\S+)') { Write-Status 'packages' 45 ('패키지 설치 중 · ' + $Matches[1]) }
    elseif ($line -match 'Installing collected') { Write-Status 'packages' 70 '패키지를 설치하고 있어요' }
  }
  if ($rc -ne 0) { throw "pip 설치 실패 (코드 $rc, install.log 참고)" }

  $hasGpu = $false
  try { $null = & nvidia-smi -L 2>$null; if ($LASTEXITCODE -eq 0) { $hasGpu = $true } } catch { $hasGpu = $false }
  if ($hasGpu) {
    Write-Status 'gpu' 75 'NVIDIA 그래픽카드 가속 라이브러리를 설치하고 있어요 (약 2GB)'
    $reqGpu = Join-Path $Resources 'requirements-gpu.txt'
    $rc = Run-Native $Py @('-m', 'pip', 'install', '--no-warn-script-location', '--disable-pip-version-check', '-r', $reqGpu) $Log {
      param($line)
      if ($line -match 'Downloading .*?(\d+\.\d+ [MG]B)') { Write-Status 'gpu' 85 ('가속 라이브러리 내려받는 중 · ' + $Matches[1]) }
    }
    if ($rc -ne 0) { Write-Status 'gpu' 90 '가속 라이브러리는 건너뛰었어요 (CPU 로 동작)'; $hasGpu = $false }
  }

  Write-Status 'check' 95 '엔진을 점검하고 있어요'
  $rc = Run-Native $Py @('-c', 'import faster_whisper, fastapi, uvicorn, cv2, PIL, mediapipe') $Log $null
  if ($rc -ne 0) { throw "엔진 점검 실패 (코드 $rc, install.log 참고)" }
  [IO.File]::WriteAllText((Join-Path $Target 'ready.json'), ('{"python":"' + $PyVer + '","gpu":' + $hasGpu.ToString().ToLower() + '}'), (New-Object Text.UTF8Encoding($false)))
  Write-Status 'done' 100 '편집 엔진 준비가 끝났어요' $true
  exit 0
} catch {
  $raw = '' + $_.Exception.Message
  Write-Trace ('FAIL line ' + $_.InvocationInfo.ScriptLineNumber + ': ' + ('' + $_.InvocationInfo.Line).Trim())
  Write-Trace ('' + $_.Exception.GetType().FullName + ': ' + $raw)
  Write-Status 'error' 0 '편집 엔진을 준비하지 못했어요' $false (Friendly-Error $raw)
  exit 1
}
