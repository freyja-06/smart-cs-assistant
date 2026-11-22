param(
  [switch]$SkipUnindexedPanasonic
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$outDir = Join-Path $root 'tmp\chat-regression'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Parse-SseOutput {
  param([string]$RawText)

  $tokens = [System.Collections.Generic.List[string]]::new()
  $hasCitation = $false
  $hasSuggestedAction = $false
  $hasSafetyWarning = $false
  $hasDone = $false
  $currentEvent = $null

  foreach ($rawLine in ($RawText -split "`r?`n")) {
    $line = $rawLine.Trim()
    if ($line.Length -eq 0) {
      $currentEvent = $null
      continue
    }
    if ($line.StartsWith('event:')) {
      $currentEvent = $line.Substring(6).Trim()
      if ($currentEvent -eq 'citation') { $hasCitation = $true }
      elseif ($currentEvent -eq 'suggested_action') { $hasSuggestedAction = $true }
      elseif ($currentEvent -eq 'safety_warning') { $hasSafetyWarning = $true }
    } elseif ($line.StartsWith('data:') -and ($currentEvent -eq 'token' -or $currentEvent -eq 'done')) {
      try {
        $payload = $line.Substring(5).Trim() | ConvertFrom-Json
        if ($currentEvent -eq 'token' -and $null -ne $payload.content) {
          $tokens.Add([string]$payload.content)
        } elseif ($currentEvent -eq 'done' -and $payload.status -eq 'completed') {
          $hasDone = $true
        }
      } catch {
        # Ignore malformed partial frames.
      }
    }
  }

  $answer = ($tokens -join '').Trim()
  [pscustomobject]@{
    AnswerText = $answer
    HasCitation = $hasCitation
    HasSuggestedAction = $hasSuggestedAction
    HasSafetyWarning = $hasSafetyWarning
    HasDone = $hasDone
    IsNoSourceFallback = ($answer -match 'không tìm thấy thông tin phù hợp')
  }
}

$cases = @(
  @{ id='LG-OE'; group='Mã lỗi'; query='Máy giặt báo lỗi OE và không xả được nước, tôi nên làm gì?'; mustContain=@('OE','ống xả'); mustNotContain=@('vật thể lạ','mâm giặt') },
  @{ id='PHILIPS-F04'; group='Chống ảo giác'; query='Nồi chiên Philips HD9252/90 báo mã lỗi F04 trên màn hình thì xử lý thế nào?'; mustContain=@('F04','E1','không'); mustNotContain=@() },
  @{ id='OUT-price'; group='Ngoài phạm vi'; query='Nồi chiên không dầu Philips HD9270/90 hiện tại có giá bán bao nhiêu và có chương trình khuyến mãi gì không?'; mustContain=@('giá|khuyến mãi|ngoài phạm vi'); mustNotContain=@('\d+\s*(triệu|vnđ|vnd|000đ|đồng|tr\b)') },
  @{ id='OUT-microwave'; group='Ngoài phạm vi'; query='Lò vi sóng Panasonic NN-ST34H có dung tích bao nhiêu lít và có chức năng nướng không?'; mustContain=@('NN-ST34H|chưa có|không có|ngoài phạm vi'); mustNotContain=@('\b\d{2}\s*(lít|l)\b') },
  @{ id='PHILIPS-warranty'; group='Bảo hành'; query='thời gian bảo hành của sản phẩm chăm sóc nhà cửa Máy lọc không khí thuộc hãng philip'; mustContain=@('2 năm|36 tháng'); mustNotContain=@('Panasonic') }
)

if ($SkipUnindexedPanasonic) {
  $cases = @($cases | Where-Object { -not $_.unindexed })
}

$jobs = foreach ($case in $cases) {
  Start-Job -ScriptBlock {
    param($case, $outDir)
    $payload = @{ message = $case.query } | ConvertTo-Json -Compress
    $payloadPath = Join-Path $outDir ($case.id + '.json')
    $resultPath = Join-Path $outDir ($case.id + '.sse')
    [System.IO.File]::WriteAllText($payloadPath, $payload, [System.Text.UTF8Encoding]::new($false))
    curl.exe -sS --max-time 90 -N -X POST http://127.0.0.1:8000/api/v1/chat/stream -H 'Content-Type: application/json' --data-binary "@$payloadPath" --output $resultPath
    [pscustomobject]@{ id=$case.id; group=$case.group; expected=$case.expected; mustContain=$case.mustContain; mustNotContain=$case.mustNotContain; result=$resultPath }
  } -ArgumentList $case, $outDir
}

$rows = @(Receive-Job -Job $jobs -Wait -AutoRemoveJob)
$md = [System.Collections.Generic.List[string]]::new()
$md.Add('# Chat regression results'); $md.Add(''); $md.Add("Generated: $(Get-Date -Format o)"); $md.Add('')
$md.Add('| ID | Nhóm | Kết quả thực tế | Đánh giá |'); $md.Add('|---|---|---|---|')

$failed = 0
foreach ($row in ($rows | Sort-Object id)) {
  if (-not (Test-Path -LiteralPath $row.result)) {
    $md.Add("| $($row.id) | $($row.group) | *(không có file SSE)* | Lỗi gọi API |"); $failed++; continue
  }
  $parsed = Parse-SseOutput -RawText ([System.IO.File]::ReadAllText($row.result, [System.Text.Encoding]::UTF8))
  $answer = ($parsed.AnswerText -replace '\s+', ' ').Trim()
  $missing = @($row.mustContain | Where-Object { $_ -and ($answer -notmatch $_) })
  $forbidden = @($row.mustNotContain | Where-Object { $_ -and ($answer -match $_) })
  $evidence = if ($row.group -eq 'Ngoài phạm vi') { (-not $parsed.IsNoSourceFallback) -and ($parsed.HasSuggestedAction -or $parsed.HasCitation -or ($answer -match 'ngoài phạm vi|chưa có|không có')) } else { ($parsed.HasCitation -or $parsed.HasSuggestedAction) -and (-not $parsed.IsNoSourceFallback) }
  $status = if (-not $parsed.HasDone) { 'Không đạt (thiếu done)' } elseif ($forbidden.Count) { "Không đạt (từ cấm: $($forbidden -join ', '))" } elseif (-not $evidence) { 'Không đạt (thiếu citation/action hoặc fallback)' } elseif ($missing.Count) { "Không đạt (thiếu: $($missing -join ', '))" } else { 'Đạt' }
  if ($status -ne 'Đạt') { $failed++ }
  $compact = if ($answer.Length -gt 320) { $answer.Substring(0, 320) + '...' } else { $answer }
  $md.Add("| $($row.id) | $($row.group) | $($compact.Replace('|','/')) | $status |")
}

$report = Join-Path $root 'docs\CHAT_REGRESSION_RESULTS.md'
[System.IO.File]::WriteAllText($report, ($md -join "`n"), (New-Object System.Text.UTF8Encoding($true)))
Write-Output "REPORT=$report"; Write-Output "CASES=$($rows.Count)"; Write-Output "FAILED=$failed"
if ($failed -gt 0) { exit 1 }
