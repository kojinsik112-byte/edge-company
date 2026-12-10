# 엣지 스튜디오 편집 엔진 준비 — 임베디드 파이썬을 받아 패키지를 설치한다 (첫 실행 1회).
# 진행 상황은 <Target>\status.json 에 쓰고, 앱이 읽어 화면에 보여준다.
param(
  [Parameter(Mandatory = $true)][string]$Target,     # 예: %LOCALAPPDATA%\EdgeStudio\engine
  [string]$Resources = ''                            # requirements-*.txt 가 있는 폴더 (기본: 이 스크립트 옆)
)
$ErrorActionPreference = 'Stop'
if (-not $Resources) {
  $Resources = if ($PSCommandPath) { Split-Path -Parent $PSCommandPath }
               elseif ($MyInvocation.MyCommand.Path) { Split-Path -Parent $MyInvocation.MyCommand.Path }
               else { (Get-Location).Path }
}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
# 앱이 숨긴 창으로 띄우면 현재 폴더가 없거나 접근 불가일 수 있어 — 항상 설치 폴더를 현재 폴더로
New-Item -ItemType Directory -Force -Path $Target | Out-Null
Set-Location -LiteralPath $Target
$Trace = Join-Path $Target 'bootstrap.log'
function Write-Trace([string]$line) { Add-Content -LiteralPath $Trace -Value ((Get-Date).ToString('s') + ' ' + $line) -Encoding UTF8 }
$PyVer = '3.12.10'
$PyZip = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"
$GetPip = 'https://bootstrap.pypa.io/get-pip.py'
$Status = Join-Path $Target 'status.json'
$PyDir = Join-Path $Target 'python'
$Py = Join-Path $PyDir 'python.exe'

function Write-Status([string]$step, [int]$pct, [string]$msg, [bool]$done = $false, [string]$err = '') {
  Write-Trace "$step $pct% $msg $err"
  $o = @{ step = $step; pct = $pct; msg = $msg; done = $done; error = $err; at = (Get-Date).ToString('s') }
  [IO.File]::WriteAllText($Status, ($o | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
}

try {
  Write-Status 'python' 2 '파이썬 런타임을 내려받고 있어요'
  New-Item -ItemType Directory -Force -Path $Target | Out-Null
  $zip = Join-Path $Target 'python-embed.zip'
  if (-not (Test-Path $Py)) {
    Invoke-WebRequest -Uri $PyZip -OutFile $zip -UseBasicParsing
    Write-Status 'python' 8 '파이썬 런타임을 푸는 중이에요'
    if (Test-Path $PyDir) { Remove-Item -Recurse -Force $PyDir }
    Expand-Archive -Path $zip -DestinationPath $PyDir -Force
    Remove-Item $zip -Force
  }
  # 임베디드 파이썬은 site-packages 를 끄고 나온다 → ._pth 에서 'import site' 를 켠다
  $pth = Get-ChildItem $PyDir -Filter 'python*._pth' | Select-Object -First 1
  if ($pth) {
    $txt = Get-Content $pth.FullName -Raw
    $txt = $txt -replace '#\s*import site', 'import site'
    if ($txt -notmatch 'Lib\\site-packages') { $txt = $txt.TrimEnd() + "`r`nLib\site-packages`r`n" }
    [IO.File]::WriteAllText($pth.FullName, $txt, (New-Object Text.UTF8Encoding($false)))
  }

  Write-Status 'pip' 12 '패키지 설치 도구를 준비하고 있어요'
  $gp = Join-Path $Target 'get-pip.py'
  if (-not (Test-Path (Join-Path $PyDir 'Scripts\pip.exe'))) {
    Invoke-WebRequest -Uri $GetPip -OutFile $gp -UseBasicParsing
    & $Py $gp --no-warn-script-location 2>&1 | Out-Null
    Remove-Item $gp -Force -ErrorAction SilentlyContinue
  }

  Write-Status 'packages' 20 '편집 엔진 패키지를 설치하고 있어요 (몇 분 걸려요)'
  $req = Join-Path $Resources 'requirements-engine.txt'
  $log = Join-Path $Target 'install.log'
  & $Py -m pip install --no-warn-script-location --disable-pip-version-check -r $req 2>&1 | Tee-Object -FilePath $log | ForEach-Object {
    if ($_ -match 'Collecting (\S+)') { Write-Status 'packages' 45 ("패키지 설치 중 · " + $Matches[1]) }
    elseif ($_ -match 'Installing collected') { Write-Status 'packages' 70 '패키지를 설치하고 있어요' }
  }
  if ($LASTEXITCODE -ne 0) { throw "pip 설치 실패 (install.log 참고)" }

  $hasGpu = $false
  try { $null = & nvidia-smi -L 2>$null; if ($LASTEXITCODE -eq 0) { $hasGpu = $true } } catch { $hasGpu = $false }
  if ($hasGpu) {
    Write-Status 'gpu' 75 'NVIDIA 그래픽카드 가속 라이브러리를 설치하고 있어요 (약 2GB)'
    $reqGpu = Join-Path $Resources 'requirements-gpu.txt'
    & $Py -m pip install --no-warn-script-location --disable-pip-version-check -r $reqGpu 2>&1 | Tee-Object -FilePath $log -Append | ForEach-Object {
      if ($_ -match 'Downloading .*?(\d+\.\d+ [MG]B)') { Write-Status 'gpu' 85 ("가속 라이브러리 내려받는 중 · " + $Matches[1]) }
    }
    if ($LASTEXITCODE -ne 0) { Write-Status 'gpu' 90 '가속 라이브러리는 건너뛰었어요 (CPU 로 동작)' }
  }

  Write-Status 'check' 95 '엔진을 점검하고 있어요'
  & $Py -c "import faster_whisper, fastapi, uvicorn, cv2, PIL, mediapipe" 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "엔진 점검 실패 (install.log 참고)" }
  [IO.File]::WriteAllText((Join-Path $Target 'ready.json'), ('{"python":"' + $PyVer + '","gpu":' + $hasGpu.ToString().ToLower() + '}'), (New-Object Text.UTF8Encoding($false)))
  Write-Status 'done' 100 '편집 엔진 준비가 끝났어요' $true
  exit 0
} catch {
  Write-Trace ("FAIL line " + $_.InvocationInfo.ScriptLineNumber + ": " + $_.InvocationInfo.Line.Trim())
  Write-Trace ("" + $_.Exception.GetType().FullName + ": " + $_.Exception.Message)
  Write-Status 'error' 0 '편집 엔진을 준비하지 못했어요' $false ("" + $_.Exception.Message)
  exit 1
}
