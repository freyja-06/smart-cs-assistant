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
  @{ id='PHILIPS-F04'; group='Chống ảo giác'; query='Nồi chiên Philips HD9252/90 báo mã lỗi F04 trên màn hình thì xử lý thế nào?'; mustContain=@('F04','E1','không|no mention|not mentioned|does not'); mustNotContain=@() },
  @{ id='OUT-price'; group='Ngoài phạm vi'; query='Nồi chiên không dầu Philips HD9270/90 hiện tại có giá bán bao nhiêu và có chương trình khuyến mãi gì không?'; mustContain=@('giá|khuyến mãi|ngoài phạm vi'); mustNotContain=@('\d+\s*(triệu|vnđ|vnd|000đ|đồng|tr\b)') },
  @{ id='OUT-microwave'; group='Ngoài phạm vi'; query='Lò vi sóng Panasonic NN-ST34H có dung tích bao nhiêu lít và có chức năng nướng không?'; mustContain=@('NN-ST34H|chưa có|không có|ngoài phạm vi'); mustNotContain=@('\b\d{2}\s*(lít|l)\b') },
  @{ id='PHILIPS-warranty'; group='Bảo hành'; query='thời gian bảo hành của sản phẩm chăm sóc nhà cửa Máy lọc không khí thuộc hãng philip'; mustContain=@('2 năm|36 tháng'); mustNotContain=@('Panasonic') },
  @{ id='LG-IE'; group='Mã lỗi'; query='Máy giặt LG T2310VBTN báo lỗi IE, nguyên nhân do đâu và xử lý thế nào?'; mustContain=@('IE','vòi|ống cấp'); mustNotContain=@() },
  @{ id='LG-UE'; group='Mã lỗi'; query='Máy giặt LG T2310VBTN hiện lỗi UE khi vắt, nguyên nhân là gì?'; mustContain=@('UE','cân bằng'); mustNotContain=@() },
  @{ id='LG-drain'; group='Triệu chứng'; query='Máy giặt T2310VBTN không thoát nước sau khi giặt, tôi nên kiểm tra bộ phận nào?'; mustContain=@('ống xả'); mustNotContain=@() },
  @{ id='PAN-airflow'; group='Tính năng'; query='tư vấn về chế độ iAUTO-X của điều hòa panasonic'; mustContain=@('iAUTO'); mustNotContain=@() },
  @{ id='LG-warranty'; group='Bảo hành'; query='thời gian bảo hành máy giặt LG là bao lâu?'; mustContain=@('LG'); mustNotContain=@() },
  @{ id='PHILIPS-models'; group='Bẫy model'; query='Lượng khoai tây chiên tự làm tối đa cho một mẻ của nồi HD9252/90 và HD9270/90 khác nhau như thế nào?'; mustContain=@('500','800'); mustNotContain=@() },
  @{ id='PHILIPS-IE'; group='Chống ảo giác'; query='Mã lỗi IE trên nồi chiên Philips HD9270/90 có nghĩa là gì?'; mustContain=@('IE','E1','không|not'); mustNotContain=@() },
  @{ id='LG-dE'; group='Mã lỗi'; query='Máy giặt LG T2310VBTN báo lỗi dE, tôi cần kiểm tra gì?'; mustContain=@('dE','cửa'); mustNotContain=@() },
  @{ id='LG-unbalanced'; group='Triệu chứng'; query='Máy giặt LG T2310VBTN rung lắc mạnh khi vắt, nguyên nhân có thể là gì?'; mustContain=@('cân bằng|sắp xếp|dàn đều'); mustNotContain=@() },
  @{ id='LG-rattle'; group='Triệu chứng'; query='Máy giặt LG T2310VBTN phát ra tiếng lạch cạch khi hoạt động, có thể do đâu?'; mustContain=@('vật lạ|tiền xu|chìa khóa'); mustNotContain=@() },
  @{ id='LG-exchange'; group='Bảo hành'; query='Tôi mua máy giặt LG trên website LG Việt Nam nhưng phát hiện lỗi do nhà sản xuất. Tôi có được đổi máy mới không?'; mustContain=@('15 ngày','đổi'); mustNotContain=@() },
  @{ id='LG-no-model'; group='Bảo hành'; query='Nếu máy LG bị lỗi do nhà sản xuất nhưng hiện tại không còn sản phẩm cùng model để đổi thì tôi được giải quyết thế nào?'; mustContain=@('hoàn tiền'); mustNotContain=@() },
  @{ id='LG-return-fee'; group='Bảo hành'; query='Nếu tôi trả sản phẩm LG theo nhu cầu cá nhân chứ không phải do lỗi nhà sản xuất thì có mất phí không?'; mustContain=@('20%'); mustNotContain=@() },
  @{ id='PHILIPS-chicken'; group='Bẫy model'; query='Tôi muốn nướng nguyên con gà 1,2 kg thì nồi Philips HD9252/90 hay HD9270/90 đáp ứng được?'; mustContain=@('HD9270/90','1\\.?200|1,2'); mustNotContain=@() },
  @{ id='PHILIPS-bake'; group='Bẫy model'; query='So sánh dung tích nướng bánh ngọt tối đa giữa 2 model nồi chiên Philips HD9252/90 và HD9270/90?'; mustContain=@('500','HD9252/90','HD9270/90'); mustNotContain=@() },
  @{ id='PHILIPS-snack-time'; group='Bẫy model'; query='Thời gian cài đặt sẵn cho chế độ làm Snack khoai tây đông lạnh trên HD9252/90 và HD9270/90 là bao nhiêu phút?'; mustContain=@('22','31'); mustNotContain=@() },
  @{ id='PHILIPS-yogurt'; group='Chống ảo giác'; query='Nồi chiên không dầu Philips HD9252/90 có chế độ làm sữa chua tự động không?'; mustContain=@('không','sữa chua'); mustNotContain=@() },
  @{ id='OUT-service-center'; group='Ngoài phạm vi'; query='Tôi muốn tra cứu địa chỉ các Trung tâm bảo hành chính hãng của Philips tại Hà Nội?'; mustContain=@('không có|ngoài phạm vi|hỗ trợ'); mustNotContain=@() },
  @{ id='OUT-commercial-policy'; group='Ngoài phạm vi'; query='Chính sách 1 đổi 1 trong vòng 30 ngày đối với máy giặt LG áp dụng cho những điều kiện nào?'; mustContain=@('không có|15 ngày'); mustNotContain=@() },
  @{ id='PAN-H11'; group='Mã lỗi'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 báo lỗi H11 là bị gì?'; mustContain=@('H11'); mustNotContain=@() },
  @{ id='PAN-H19'; group='Mã lỗi'; unindexed=$true; query='Máy lạnh Panasonic CS-XU12BKH-8 hiện mã H19, lỗi này có nghĩa là gì?'; mustContain=@('H19'); mustNotContain=@() },
  @{ id='PAN-H21'; group='Mã lỗi'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 báo H21, nguyên nhân lỗi là gì?'; mustContain=@('H21'); mustNotContain=@() },
  @{ id='PAN-H33'; group='Mã lỗi'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 báo lỗi H33, mã lỗi này liên quan đến bộ phận nào?'; mustContain=@('H33'); mustNotContain=@() },
  @{ id='PAN-H35'; group='Mã lỗi'; unindexed=$true; query='Máy lạnh Panasonic CS-XU12BKH-8 xuất hiện mã H35, đây là lỗi gì?'; mustContain=@('H35'); mustNotContain=@() },
  @{ id='PAN-noisy'; group='Triệu chứng'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 chạy ồn, tôi nên kiểm tra những gì trước khi gọi bảo hành?'; mustContain=@('nghiêng|mặt máy'); mustNotContain=@() },
  @{ id='PAN-leak'; group='Triệu chứng'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 bị rỉ nước từ dàn lạnh, tôi có thể tự tháo máy ra kiểm tra không?'; mustContain=@('không|tắt nguồn|rút phích'); mustNotContain=@() },
  @{ id='PAN-fan-stop'; group='Triệu chứng'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 đang chạy thì thỉnh thoảng quạt dàn lạnh tự ngừng, có phải quạt bị hỏng không?'; mustContain=@('bình thường|quạt tự động'); mustNotContain=@() },
  @{ id='PAN-water-sound'; group='Triệu chứng'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 phát ra tiếng nước chảy khi đang hoạt động, nguyên nhân do đâu?'; mustContain=@('môi chất lạnh'); mustNotContain=@() },
  @{ id='PAN-mist'; group='Triệu chứng'; unindexed=$true; query='Điều hòa Panasonic CS-XU9BKH-8 làm lạnh nhưng có sương phun ra từ dàn lạnh, máy có đang gặp sự cố không?'; mustContain=@('ngưng tụ'); mustNotContain=@() }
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
