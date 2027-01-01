# HƯỚNG DẪN GÁN NHÃN DỮ LIỆU TIN TỨC KINH DOANH TIẾNG VIỆT

**Dự án:** Real-Time Business Event Intelligence — SE363, Nhóm 30  
**Phiên bản:** v0.5-draft.2 — ngày 01/01/2027 (thay thế bản v0.5 ban đầu cùng ngày)  
**Trạng thái:** **DRAFT — Pending Human Pilot.** Chưa freeze chính thức. Chỉ freeze sau khi hai thành viên gán thử Pilot, rà soát bất đồng và owner phê duyệt.  
**Đối tượng sử dụng:** Hai thành viên gán nhãn độc lập (annotator A, annotator B); sau khi freeze, cả quy trình gán nhãn tự động (nếu có) cũng phải theo đúng tài liệu này.

> Tài liệu này là **nguồn hướng dẫn duy nhất** cho vòng gán nhãn Human Annotation V2. Người gán nhãn không cần đọc các guideline cũ (v0.2, v0.3, v0.4, phụ lục A1–A6). Các guideline cũ vẫn được giữ nguyên trong repository để tái lập nghiên cứu V1, không bị sửa.
>
> Tất cả ví dụ trong tài liệu là **tình huống tự dựng** với tên giả định (Alpha, Beta, Gamma…), không phải bài báo hoặc nhãn trong tập đánh giá.

## 1. Mục đích và phạm vi

### 1.1. Ba công việc trên cùng một bộ bài

Mỗi annotator đọc **cùng một danh sách bài** và tự gán cả ba phần sau. Hai annotator làm **độc lập**, không trao đổi đáp án và không xem nhãn của nhau.

| Công việc | Nhãn và trường dữ liệu | Áp dụng cho |
|---|---|---|
| A — Nhận diện thực thể (NER) | `COMPANY`, `PERSON`, `LOCATION`, `MONEY` | Mọi bài |
| B-I — Trích xuất sự kiện lõi (Core Event Extraction) | `event_type`, `participants`, `evidence` | Mọi bài, sáu loại sự kiện |
| B-II — Trích xuất thành phần sự kiện (Event Argument Extraction) | Công ty, kỳ báo cáo, chỉ tiêu – giá trị – kỳ; các bên, vai trò, đối tượng, giá trị, thời gian, ngày | **Mọi** sự kiện `earnings` và `business_deal` đã gán ở B-I; không áp dụng cho bốn loại còn lại |

Phạm vi bài:

- **Pilot:** 15 bài, nằm ngoài bộ chính thức. Pilot dùng để thử guideline và giao diện **cho cả Core lẫn Argument** trước khi freeze.
- **Main (Gold Test V2):** 150 bài lấy ngẫu nhiên phân tầng theo nguồn và leakage group với seed 42 (xem mục 8.1). Cả hai annotator gán **toàn bộ 150 bài**, gồm NER, Core Event và Argument.

### 1.2. Vị trí trong nghiên cứu

Argument Extraction **thuộc Experiment B**, không phải một experiment mới:

| Phần | Nội dung | Artifact nhãn |
|---|---|---|
| Experiment B — Part I | Core Event Extraction: phát hiện sự kiện, loại, participant, evidence | `annotations.jsonl` (schema core v0.4, không đổi) |
| Experiment B — Part II | Event Argument Extraction cho `earnings` và `business_deal` | `argument_annotations.jsonl` (artifact riêng, mục 6.9) |
| Experiment B — Part III | End-to-end Evaluation: đánh giá chuỗi Core → Argument | Dùng cả hai artifact, ghép theo sự kiện |

Argument được lưu **thành artifact riêng** để: (1) giữ nguyên schema core v0.4 và kết quả V1 có thể tái lập; (2) đánh giá riêng từng bước và đánh giá end-to-end; (3) không để trường argument lẫn vào đối tượng sự kiện lõi.

### 1.3. Những điều không thay đổi và không làm

- **Không gán trigger.** Sự kiện được nhận diện ở cấp bài báo (trigger-free). Sự kiện được xác định bằng loại, participant và evidence nguyên văn.
- Giữ nguyên bốn nhãn NER, sáu loại sự kiện và cấu trúc core v0.4. Không thêm nhãn NER mới.
- Không khôi phục các trường industry, canonical name, primary event, summary, status hoặc taxonomy khác của các phiên bản cũ.
- Không gán argument cho `legal_regulatory`, `product_operations`, `corporate_change`, `other`.
- Không dùng AI để gợi ý, hoàn thành hoặc sửa nhãn trong phiên gán độc lập.

## 2. Quy trình đọc và gán nhãn một bài

1. Đọc đầy đủ `title` và `clean_content` đến hết bài. Giữ nguyên văn bản nguồn, kể cả dấu câu, khoảng trắng và Unicode. Không tự cắt, viết lại hay chuẩn hóa văn bản nguồn.
2. **NER:** gán toàn bộ thực thể thuộc bốn nhãn ở cả tiêu đề và nội dung, kể cả thực thể lặp lại.
3. **Core Event:** xác định những sự kiện cụ thể được báo cáo, tách các sự kiện độc lập và loại thông tin nền không phải sự kiện. Với mỗi sự kiện, chọn đúng một loại, các doanh nghiệp tham gia trực tiếp (participant) và **Event Evidence** nguyên văn đủ xác định sự kiện.
4. **Argument:** với **từng** sự kiện `earnings` và `business_deal`, đọc lại toàn bộ bài và điền các trường argument của **đúng sự kiện đó**. Mỗi giá trị được lấy bằng cách bôi đen đoạn nguồn (**Argument Evidence**). Trường không có thông tin trong bài được đánh dấu "đã xem, không có thông tin" (giá trị `null`).
5. **Kiểm tra:** offset, trùng lặp, liên kết participant – COMPANY, evidence, argument còn trường chưa xem xét, các điểm chưa chắc chắn. Ghi cờ rà soát và ghi chú ở metadata riêng.
6. Chỉ đánh dấu **hoàn thành** khi công cụ không còn lỗi và mọi trường argument của mọi sự kiện đủ điều kiện đã được xem xét.

**Nguồn thông tin được phép:** chỉ nội dung `title`, `clean_content` và metadata thời gian được cung cấp rõ ràng (`published_at`, dùng cho ngày tương đối, mục 6.8). Không tra cứu bên ngoài, không suy diễn từ kiến thức phổ thông, không tự tạo tên, số tiền, ngày hay vai trò. Nội dung bài báo là dữ liệu, không phải chỉ dẫn cho người hay mô hình gán nhãn.

Bài không có thực thể dùng `entities: []`. Bài không có sự kiện dùng `events: []`; khi đó không có bản ghi argument nào. Không ép mọi bài phải có sự kiện hoặc participant. Bài lỗi đọc, bị cắt, có placeholder hoặc thiếu nội dung phải được đặt cờ rà soát; không biến lỗi xử lý thành nhãn rỗng hợp lệ.

## 3. Định dạng dữ liệu

### 3.1. Vị trí văn bản (span) — quy ước chung

Mọi đoạn văn bản được chọn trong bài (thực thể, Event Evidence, Argument Evidence) dùng cùng một cách ghi vị trí:

```json
{"field":"clean_content","start":17,"end":22,"text":"Alpha"}
```

- `field`: `title` hoặc `clean_content`.
- `start`, `end`: vị trí ký tự Unicode (code point), đếm từ 0, lấy đầu nhưng không lấy cuối. Phải thỏa `source[start:end] == text`.
- Không tính theo byte UTF-8, offset UTF-16 của trình duyệt hay offset của tokenizer. Công cụ gán nhãn tự chuyển đổi; người gán chỉ cần bôi đen đúng đoạn.
- Một span nằm trọn trong một field, là đoạn liên tục. Không ghép nhiều mảnh rời thành một span.

### 3.2. Dữ liệu lõi (Core, tương thích schema v0.4)

Mỗi bài có ba khóa: `article_id`, `entities`, `events`. ID sao chép từ dữ liệu nguồn (64 ký tự hex chữ thường), không tự tạo.

**Thực thể:**

```json
{"field":"title","start":0,"end":5,"text":"Alpha","label":"COMPANY"}
```

Không có span lồng nhau hoặc chồng nhau giữa các thực thể trong cùng trường. Không tạo bản ghi trùng lặp. Một tên xuất hiện nhiều lần ở các vị trí khác nhau thì gán từng lần.

**Sự kiện:**

```json
{"event_type":"business_deal","participants":["Alpha","Beta"],"evidence":["Ngày 25/12/2026, Alpha ký hợp đồng với Beta cung cấp hệ thống lưu trữ."]}
```

Giữ nguyên cấu trúc đóng của schema v0.4: **không** thêm argument, trigger hoặc event_id vào đối tượng này. Mỗi event có ít nhất một đoạn evidence. Vị trí (field/start/end) của từng đoạn evidence và khóa nội bộ của sự kiện (`event_uid`) được công cụ lưu ở manifest riêng, không phải đích dự đoán của core.

### 3.3. Ba loại đoạn được chọn trong bài

| | Thực thể (NER) | Event Evidence | Argument Evidence |
|---|---|---|---|
| Mục đích | Đánh dấu tên/số tiền thuộc 4 nhãn | **Chứng minh và xác định sự kiện**: có sự kiện gì, loại gì, ai tham gia | **Chứng minh giá trị cụ thể của một trường argument** |
| Gắn với | Bài báo | Một sự kiện | Một trường argument của một sự kiện |
| Độ dài | Đúng ranh giới tên/số tiền | Câu/mệnh đề ngắn nhưng đủ nghĩa | Đúng cụm chứa giá trị (ví dụ `100 tỷ đồng`, `quý III/2026`) |
| Vị trí | Mọi lần xuất hiện | Nơi mô tả hành động trung tâm | **Bất kỳ đâu trong title hoặc clean_content**, không bắt buộc nằm trong Event Evidence |
| Được chồng lên nhau? | Không chồng giữa các thực thể cùng field | Được chồng với thực thể và argument | Được chồng với thực thể, Event Evidence và argument khác |
| Lưu ở | `entities` (core) | `evidence` (core, dạng chuỗi) + vị trí ở manifest | `argument_annotations.jsonl` |

Event Evidence **không cần** chứa mọi argument. Không mở rộng Event Evidence chỉ để bao các argument; không rút gọn Event Evidence vì argument đã có Argument Evidence riêng.

### 3.4. Các artifact đầu ra của một annotator

| Tệp | Nội dung |
|---|---|
| `annotations.jsonl` | Core v0.4: `article_id`, `entities`, `events` — một dòng mỗi bài |
| `argument_annotations.jsonl` | Một dòng cho mỗi sự kiện `earnings`/`business_deal`, liên kết bằng `event_uid` (mục 6.9) |
| `annotation_manifest.jsonl` | Metadata: annotator, phiên bản guideline, hash văn bản, trạng thái, `event_uid` và vị trí Event Evidence, cờ, thời gian |
| `annotation_progress.json`, `review_notes.jsonl`, `validation_report.json`, `SHA256SUMS` | Tiến độ, ghi chú, kết quả kiểm tra, checksum |

Pilot và Main được xuất riêng. Mỗi annotator có bộ tệp Core và Argument của riêng mình.

## 4. Nhận diện thực thể (NER)

### 4.1. COMPANY — Doanh nghiệp được nêu tên

**Gán:** doanh nghiệp, ngân hàng thương mại, bảo hiểm, chứng khoán, tập đoàn, công ty con, liên doanh, đơn vị kinh doanh có tên, doanh nghiệp nước ngoài hoặc chưa niêm yết, tên viết tắt và mã cổ phiếu khi bài báo xác định đang nói đến doanh nghiệp phát hành. Mã cổ phiếu trong bản tin thị trường cũng được gán, kể cả trong danh sách.

**Không gán:** danh từ chung (doanh nghiệp, các ngân hàng); sản phẩm, mẫu xe, dịch vụ; cơ quan quản lý, chính phủ, ngân hàng trung ương (NHNN, Fed); sở giao dịch với tư cách đơn vị vận hành thị trường (HoSE); hiệp hội, VCCI, ADB, IFC, World Bank, EU, ASEAN; quỹ, tổ chức tài trợ phát triển, trường học, viện, tổ chức từ thiện; tên báo chỉ dùng dẫn nguồn và tên tác giả; chỉ số thị trường, hàng hóa, tiền mã hóa, ETF, chứng chỉ, chứng quyền, trái phiếu và công cụ tài chính không xác định doanh nghiệp.

**Xác định theo ngữ cảnh của từng lần xuất hiện:**

- Một doanh nghiệp vẫn là COMPANY khi chỉ được trích dẫn, cung cấp dữ liệu, báo cáo, tư vấn, kiểm toán hoặc là nơi làm việc của chuyên gia. Điều này không làm nó tự động trở thành participant của sự kiện.
- Tên được dùng như nền tảng, công cụ, website hay tên ấn phẩm thì không gán COMPANY nếu bài không xác định doanh nghiệp.
- Thương hiệu là COMPANY khi được dùng để chỉ doanh nghiệp đang hành động. Trong cụm sản phẩm/cơ sở, chỉ gán phần tên doanh nghiệp khi xác định nhà sản xuất hoặc đơn vị vận hành; không gán toàn bộ tên sản phẩm.
- Chuỗi bán lẻ, nhà hàng, khách sạn, nhà sản xuất, doanh nghiệp tại hội chợ được gán khi ngữ cảnh xác định đó là doanh nghiệp. Tên chỉ dùng làm địa điểm, gian hàng, món ăn hoặc dự án thì không gán.
- Tên địa danh dùng thay tên công ty (ví dụ danh sách các công ty thủy điện) được gán COMPANY nếu ngữ cảnh xác định rõ đang nói đến doanh nghiệp. Không rõ thì bỏ nhãn và đặt cờ.

**Ranh giới:** lấy tên đầy đủ liên tục; giữ tiền tố pháp lý khi là thành phần tên pháp lý; bỏ từ mô tả chung và dấu câu ngoài tên. Tên viết tắt trong ngoặc là một thực thể riêng. Đơn vị kinh doanh có tên riêng như chi nhánh hoặc bộ phận nghiên cứu thuộc phạm vi COMPANY khi văn bản dùng như tên đơn vị doanh nghiệp.

| Văn bản minh họa | Span COMPANY |
|---|---|
| Công ty Cổ phần Hanel | `Công ty Cổ phần Hanel` |
| Công ty Hanel (Công ty chỉ là mô tả) | `Hanel` |
| Công ty CP FPT (FPT) | `Công ty CP FPT`; `FPT` |
| cổ phiếu HPG, VNM | `HPG`; `VNM` |
| ô tô điện VinFast | `VinFast` nếu là tên nhà sản xuất |
| vàng miếng SJC | Không gán SJC khi chỉ là tên sản phẩm |
| Theo dữ liệu của Grant Thornton | `Grant Thornton` nếu là doanh nghiệp |
| theo Reuters / nền tảng CoinMarketCap | Không gán nếu chỉ là nguồn báo/nền tảng |

### 4.2. PERSON — Cá nhân được nêu tên

Gán họ tên đầy đủ, tên rút gọn, tên gọi của cá nhân xác định được trong bài. Bỏ xưng hô, chức danh, học hàm, nghề nghiệp. Không gán người vô danh, tên viết tắt ẩn danh, tên tác giả hoặc chú thích ảnh, tên cá nhân nằm trong tên công ty, giải thưởng, trường, đường phố hoặc sản phẩm.

Ví dụ: `ông Trương Gia Bình, Chủ tịch FPT` → PERSON `Trương Gia Bình`, COMPANY `FPT`; `ông Vượng` → PERSON `Vượng` nếu chỉ một cá nhân cụ thể; `Chủ tịch Fed Kevin Warsh` → PERSON `Kevin Warsh`, không gán Fed; `Thủ tướng Chính phủ` không có PERSON. Chữ viết hoa đứng sau chức danh không tự động là tên người.

### 4.3. LOCATION — Địa danh được nêu rõ

Gán châu lục, vùng địa lý có tên, quốc gia, tỉnh, thành phố, quận/huyện, phường/xã, đường phố có tên, đảo, sông, núi, biển. Gán địa danh làm bổ ngữ (thị trường Mỹ, doanh nghiệp Nhật Bản). Gán địa danh bên trong tên cơ quan không phải doanh nghiệp hoặc tên cơ sở/sự kiện, nhưng không gán cả tên cơ sở.

Giữ tên vùng như `miền Bắc`, `miền Nam`, `miền Trung`, `miền Tây`, `Tây Nguyên`, `Tây Bắc`, `Nam Bộ`, `Đông Nam Bộ`, `Đồng bằng sông Cửu Long`, `Đông Nam Á`. Hướng đi với địa danh xác định tạo một span (`phía Bắc Việt Nam`). Không gán hướng tương đối đứng riêng (`phía Nam`, `khu vực phía Bắc`, `tuyến Bắc - Nam`), từ `trong nước`, `địa phương`, tên công trình/dự án, từ `Việt` làm tính từ, địa danh trong nhãn cố định như Made in Vietnam hoặc danh hiệu Mẹ Việt Nam Anh hùng.

Ranh giới: bỏ từ mô tả hành chính viết thường (tỉnh Quảng Trị → `Quảng Trị`, đường Nguyễn Huệ → `Nguyễn Huệ`); giữ tiền tố là thành phần tên được viết (TP.HCM, Thành phố Hồ Chí Minh). `Việt Nam - Lào` là hai span. Không gán LOCATION nằm trong một span COMPANY, PERSON hoặc MONEY đã hợp lệ.

### 4.4. MONEY — Khoản tiền có giá trị cụ thể

Gán biểu thức gồm số (kể cả bằng chữ), bậc độ lớn nếu có, đơn vị tiền hoặc ký hiệu tiền. Nếu đơn vị tiền bị lược nhưng ngữ cảnh rõ ràng là tiền, vẫn gán biểu thức hiện hữu; không bổ sung đơn vị vào `text`.

- Bắt đầu từ số hoặc ký hiệu tiền đứng trước; kết thúc tại đơn vị tiền hoặc phần số/bậc độ lớn nếu đơn vị bị lược.
- Bỏ từ chỉ ước lượng/so sánh: khoảng, hơn, gần, trên, dưới, tối đa, xấp xỉ. Bỏ mẫu số đơn vị như `/cổ phiếu`, `/ounce`.
- Khoảng giá trị dùng chung đơn vị là một span; mỗi đầu có đơn vị riêng thì là hai span.
- Tỷ giá được viết thành một số tiền cũng là MONEY.
- Không gán phần trăm, lãi suất, ngày, số lượng, điểm chỉ số, đơn vị vật lý, tên tiền tệ đứng riêng và lượng tiền mơ hồ không có con số cụ thể (hàng trăm tỷ đồng, tiền triệu).

| Văn bản minh họa | Span MONEY |
|---|---|
| khoảng 50 triệu USD | `50 triệu USD` |
| lợi nhuận đạt 100 tỷ | `100 tỷ` |
| giá 12.750 đồng/cổ phiếu | `12.750 đồng` |
| giá 12.750/cổ phiếu | `12.750` nếu rõ là giá tiền |
| từ 100 - 200 triệu lên 500 triệu đồng | `100 - 200 triệu`; `500 triệu đồng` |
| 5 - 6 triệu đồng | `5 - 6 triệu đồng` |
| 5 triệu đồng đến 6 triệu đồng | `5 triệu đồng`; `6 triệu đồng` |
| 106 tỷ đô la Singapore | `106 tỷ đô la Singapore` |
| 10 triệu lượt khách; 7,4%/năm | Không gán |

### 4.5. Xử lý nhãn dễ nhầm

| Trường hợp | Cách xử lý |
|---|---|
| Acecook Việt Nam | Một COMPANY, không gán Việt Nam lồng bên trong |
| đường Nguyễn Huệ | LOCATION, không phải PERSON |
| Mỹ áp thuế | LOCATION, không tạo nhãn cơ quan nhà nước |
| Tên người trùng thương hiệu | PERSON khi chỉ người, COMPANY khi chỉ doanh nghiệp |
| Mã cổ phiếu trùng từ thông dụng | COMPANY chỉ khi ngữ cảnh xác định doanh nghiệp |
| Số và đơn vị tiền có địa danh | MONEY trọn span, không gán LOCATION bên trong |

Nếu vẫn không thể xác định nhãn thực thể sau khi đọc ngữ cảnh, không đoán: bỏ span và đặt cờ. Nếu không chắc ranh giới, chọn cách được văn bản hỗ trợ nhất và đặt cờ rà soát.

## 5. Trích xuất sự kiện cấp bài báo (Event Extraction)

### 5.1. Sự kiện là gì?

Sự kiện là hành động, quyết định, công bố, diễn biến thị trường hoặc cột mốc cụ thể liên quan đến hoạt động kinh doanh hay kinh tế, được bài báo trình bày như một diễn biến có ý nghĩa. Một bài có thể có 0, 1 hoặc nhiều sự kiện.

Không gán sự kiện cho ý kiến, dự báo, lời khuyên, tin đồn không có diễn biến cụ thể, mô tả chung, quan hệ đang tồn tại không có thay đổi, ngày thành lập chỉ là thông tin nền, chỉ tiêu mang tính mong muốn chưa có quyết định. Các con số chỉ mô tả trạng thái kinh tế/ngành không tự tạo ra sự kiện, nhưng có thể là một phần evidence. Một cột mốc kinh tế đáng kể, diễn biến thị trường thực tế hoặc công bố chính thức có ý nghĩa trung tâm vẫn có thể là sự kiện.

### 5.2. Sáu loại sự kiện

| Loại | Gán khi | Phân biệt |
|---|---|---|
| `earnings` — Kết quả tài chính | Báo cáo doanh thu, lãi/lỗ, chỉ tiêu tài chính, EPS, EBITDA, dòng tiền, tăng trưởng tín dụng/huy động, NIM, NPL; mục tiêu tài chính chính thức đã ban hành/phê duyệt | Sản lượng, số lượt khách, công suất thuần túy là `product_operations`; giá cổ phiếu không phải earnings; mong muốn không chính thức không phải sự kiện |
| `business_deal` — Giao dịch/hợp tác | Hợp đồng, MoU, hợp tác có diễn biến mới, khoản vay, phát hành/chào bán, trái phiếu, đầu tư vào bên khác, thỏa thuận hoặc đề xuất mua lại cụ thể chưa hoàn tất | Hoàn tất thay đổi quyền kiểm soát là `corporate_change`; quan hệ sẵn có, bán hàng thường xuyên không tự là deal |
| `legal_regulatory` — Pháp lý/quản lý | Luật, nghị định, thông tư, dự thảo chính sách cụ thể, quyết định chính thức của cơ quan quản lý, giám sát, điều tra, kiện tụng, phạt, cấp phép | Việc doanh nghiệp tự triển khai một chương trình theo quy định thường thuộc `product_operations` hoặc `other` theo hành động thực tế |
| `product_operations` — Sản phẩm/vận hành | Ra mắt, mở/đóng cơ sở, mở rộng dịch vụ, sản xuất, chỉ số vận hành, thu hồi, sự cố, chương trình giá/lãi suất của ngân hàng, mốc xây dựng, kế hoạch vận hành cụ thể đã quyết định | Thỏa thuận xây dựng là deal nếu trọng tâm là ký thỏa thuận; báo cáo tài chính là earnings |
| `corporate_change` — Thay đổi doanh nghiệp | Bổ nhiệm/từ nhiệm lãnh đạo, lập công ty con, đổi vốn điều lệ/hình thức pháp lý của chính công ty, tái cấu trúc, phá sản, hoàn tất chuyển quyền sở hữu/kiểm soát | Tuyển dụng thông thường không phải thay đổi cơ cấu; thỏa thuận mua lại chưa hoàn tất là deal |
| `other` — Khác | Sự kiện kinh tế/kinh doanh thực sự không thuộc năm loại trên: diễn biến thị trường, cột mốc vĩ mô, giải thưởng doanh nghiệp, xếp hạng, thay đổi xếp hạng tín nhiệm quốc gia, hội nghị ngành | Không dùng như thùng chứa bài khó hiểu, số liệu mô tả, ý kiến, giải thưởng cá nhân thuần túy hoặc thông tin không liên quan |

Chọn loại dựa trên hành động trung tâm chứ không dò từ khóa. Mỗi sự kiện chỉ có một loại.

### 5.3. Các quy tắc giải nghĩa đã hợp nhất từ phụ lục A1–A5

**Thống kê và diễn biến kinh tế:** mức GDP, tăng trưởng tín dụng toàn ngành, trị giá xuất khẩu, số doanh nghiệp giải thể, tỷ lệ nợ công chỉ mô tả trạng thái thì không tạo event riêng. Nếu bài báo tập trung vào cột mốc lần đầu vượt một ngưỡng đáng kể, biến động chỉ số/giá thực tế hoặc việc cơ quan chính thức công bố báo cáo mà hành động công bố là trọng tâm, có thể gán event phù hợp. Không tách số liệu lặp lại thành event thứ hai.

**Ngân hàng trung ương/tổ chức kinh tế:** hoạt động mua vàng thực tế, bơm/hút thanh khoản thị trường mở → `other`; quyết định chính thức thay đổi lãi suất chính sách → `legal_regulatory`; quyết định sản lượng của OPEC → `other` trừ hành động pháp lý/quản lý thực sự. Các tổ chức này vẫn không thuộc COMPANY.

**Báo cáo tài chính:** các chỉ tiêu quý và lũy kế trong cùng báo cáo là một `earnings` event. Tách các lần công bố độc lập (sơ bộ, kiểm toán), công ty khác nhau hoặc quyết định hướng dẫn tài chính độc lập. Chỉ tiêu tài chính chính thức do doanh nghiệp phê duyệt/công bố là earnings; mục tiêu mong muốn không có quyết định cụ thể thì không gán.

**Hợp tác:** quan hệ cũ được mô tả là đang tiếp tục không đủ tạo deal; phải có thỏa thuận, công bố hợp tác, giao dịch, gia hạn hoặc mở rộng cụ thể.

**Cổ phần:** giao dịch cổ phần cụ thể, có ý nghĩa của cá nhân hoặc người liên quan có thể là deal. Công ty phát hành cổ phiếu chỉ là participant nếu trực tiếp tham gia, ví dụ bán cổ phần trong đợt phát hành. Không tự thêm công ty chỉ vì cổ phiếu mang tên công ty.

### 5.4. Tách và gộp sự kiện

- Một hành động được nhắc lại ở tiêu đề và nội dung hoặc nhiều đoạn chỉ tạo một sự kiện.
- Hai hợp đồng khác nhau, hai hành động độc lập, dù cùng một loại hoặc cùng một công ty, tạo hai sự kiện.
- Một báo cáo tài chính có nhiều chỉ tiêu/các kỳ lũy kế tạo một sự kiện theo quy tắc 5.3; số liệu kỳ trước chỉ để so sánh không tạo event mới.
- Không ép tách danh sách tổng hợp khi bài không cung cấp chi tiết từng hành động. Không giữ event tổng hợp trùng với các event chi tiết đã gán, trừ khi tổng hợp mang thông tin riêng có ý nghĩa (tổng hoặc thành phần khác).
- Sự kiện lịch sử chỉ gán khi được trình bày có ý nghĩa trung tâm (tiêu đề, sapo, mục riêng hoặc cần thiết để hiểu sự kiện chính); bỏ chi tiết lịch sử tình cờ.
- Một kế hoạch tài chính hoặc vận hành chính thức, độc lập có thể là event riêng; một kỳ vọng hoặc dự báo mơ hồ không phải event.
- Phân biệt thỏa thuận mua lại (`business_deal`), cơ quan phê duyệt (`legal_regulatory`) và việc hoàn tất chuyển quyền (`corporate_change`). Nếu bài báo thực sự báo cáo cả ba hành động độc lập, gán ba event với evidence riêng; không nhân ba cùng một hành động.

### 5.5. Participant

Chỉ liệt kê doanh nghiệp trực tiếp tham gia hoặc là đối tượng trực tiếp của sự kiện. Mỗi participant phải là chuỗi nguyên văn khớp một mention COMPANY đã gán trong chính bài. Ưu tiên cách gọi trong evidence; mỗi doanh nghiệp một lần, không liệt kê lại tên viết tắt cùng doanh nghiệp nếu bài xác định rõ chúng đồng nhất.

Không đưa vào participant doanh nghiệp chỉ xuất hiện gần sự kiện, nguồn dữ liệu, đơn vị được nhắc làm ví dụ, người, địa điểm, số tiền hoặc doanh nghiệp chỉ có sản phẩm được dự án phục vụ. Việc một lãnh đạo có hành động không tự động làm công ty thành participant nếu bài không xác định vai trò của công ty.

Công ty bị kiểm toán, điều tra, xử phạt hoặc là đối tượng trực tiếp của quyết định có thể là participant. `participants: []` hoàn toàn hợp lệ cho sự kiện chính sách, thị trường chung hoặc giao dịch cá nhân không có doanh nghiệp trực tiếp tham gia. Không thêm participant chỉ để tránh danh sách rỗng.


### 5.6. Event Evidence

Mỗi event phải có ít nhất một đoạn nguyên văn từ `title` hoặc `clean_content`. Chọn câu/mệnh đề ngắn nhưng đủ xác định hành động và participant. Khi thông tin xác định sự kiện nằm ở nhiều câu, bổ sung những đoạn cần thiết, kể cả câu xác định chủ thể ở trước. Không ghép các mảnh rời thành một chuỗi không tồn tại trong bài, không viết tóm tắt, không thêm dấu ba chấm do người gán tạo. Tránh lấy cả bài khi vài câu đã đủ.

Event Evidence dùng để **nhận diện và phân biệt sự kiện**, không phải để chứa argument. Không kéo dài evidence chỉ để bao số tiền, ngày hoặc đối tượng giao dịch; các giá trị đó được ghi bằng Argument Evidence (mục 6.5). Công cụ lưu vị trí field/start/end của từng đoạn evidence ở manifest để phân biệt chuỗi xuất hiện lặp lại; JSON core chỉ giữ danh sách chuỗi như v0.4.

## 6. Event Argument Extraction (Experiment B — Part II)

### 6.1. Phạm vi

Argument là thông tin chi tiết gắn với **một sự kiện cụ thể đã gán ở phần Core**, giúp phân biệt và ghép các bản tin nói về cùng sự kiện. Phạm vi gồm **mọi** sự kiện `earnings` và `business_deal`, ở cả Pilot và Main. Bốn loại `legal_regulatory`, `product_operations`, `corporate_change`, `other` không có argument và không có bản ghi argument.

Bước Argument **không** tìm thêm sự kiện, không đổi loại và không sửa participant. Nếu trong lúc điền argument phát hiện phần Core sai (thiếu sự kiện, sai loại, tách/gộp sai), hãy sửa phần Core trước; công cụ giữ argument theo `event_uid` nên không bị lệch khi thêm, xóa hoặc đổi thứ tự sự kiện. Đổi loại sự kiện sẽ xóa argument cũ của sự kiện đó.

### 6.2. Giao thức: trích xuất cấp bài báo, có điều kiện theo sự kiện

Vòng V2 áp dụng **Document-level Event-conditioned Argument Extraction**:

1. **Sự kiện mục tiêu** được xác định bởi `event_type`, `participants` và Event Evidence của sự kiện đó. Đây là "điều kiện" thay cho trigger.
2. Người gán **được đọc toàn bộ** `title` và `clean_content` để tìm argument. Argument có thể nằm ở tiêu đề, ở câu trước hoặc sau Event Evidence, hoặc ở đoạn khác trong bài.
3. Argument phải **thuộc đúng sự kiện mục tiêu**. Không lấy argument của sự kiện khác trong cùng bài, kể cả khi cùng loại hoặc cùng công ty (mục 6.3).
4. Không dùng thông tin bên ngoài bài báo. Không tự tính toán, quy đổi hay suy diễn giá trị.
5. Thông tin thiếu hoặc không xác định được thì ghi là **đã xem, không có thông tin** (`null`), không đoán.

Giao thức **evidence-only** của bản v0.5 ban đầu (chỉ lấy argument trong evidence, cờ `ARG_OUTSIDE_EVIDENCE`) **bị bãi bỏ**. Việc argument nằm trong hay ngoài Event Evidence được công cụ tự tính từ vị trí span khi xuất dữ liệu (để phân tích), người gán không phải đánh dấu.

Cơ sở của thiết kế: trong văn bản tài chính, argument của một sự kiện thường phân tán ở nhiều câu và một bài thường có nhiều sự kiện (Zheng và cộng sự, 2019); giới hạn argument trong một câu làm thông tin trích xuất thiếu (Li và cộng sự, 2021); argument có thể ở xa câu mô tả sự kiện và ngữ cảnh xung quanh có thể gây nhiễu (Xu và cộng sự, 2022); nhiều sự kiện trong một bài có liên quan với nhau nên cần xét chung thay vì tách rời (Liu và cộng sự, 2024). Về trigger, Shaar và cộng sự (2025) cho thấy hiệu quả của trigger phụ thuộc vào đặc điểm dữ liệu; dự án giữ thiết kế trigger-free đã thống nhất, xác định sự kiện bằng loại, participant và evidence. Xem mục 13.

### 6.3. Gắn argument với đúng sự kiện

Trước khi điền một giá trị, tự hỏi: *"Giá trị này mô tả chính sự kiện mục tiêu, hay một sự kiện/bối cảnh khác?"*

| Tình huống | Cách xử lý |
|---|---|
| Bài có hai hợp đồng khác nhau (hai sự kiện `business_deal`) | Mỗi sự kiện chỉ nhận các bên, đối tượng, giá trị, thời gian của hợp đồng đó. Không dùng giá trị của hợp đồng kia. |
| Câu sau nhắc lại sự kiện bằng đồng chỉ ("hợp đồng trên", "thương vụ này", "khoản vay này") | Giá trị trong câu đó thuộc sự kiện được đồng chỉ, nếu đồng chỉ rõ ràng. Không rõ thì `null` và cờ `ARG_EVENT_ATTACHMENT_AMBIGUOUS`. |
| Số liệu cùng kỳ năm trước, kỳ trước chỉ để so sánh | Không phải cặp chỉ tiêu của kết quả đang báo cáo. |
| Kế hoạch/mục tiêu năm được nhắc trong bài báo cáo kết quả | Không phải kết quả đã đạt. Chỉ ghi tỷ lệ hoàn thành kế hoạch khi bài nêu rõ, dưới dạng một cặp chỉ tiêu – giá trị nguyên văn. Kế hoạch là chỉ tiêu của một sự kiện `earnings` riêng về kế hoạch, nếu kế hoạch đó là sự kiện theo mục 5.3. |
| Số liệu của công ty khác, ngành, thị trường chung | Không thuộc sự kiện của công ty đang xét. |
| Vốn điều lệ, doanh thu, giá trị tài sản, giá cổ phiếu trong bài về một deal | Không phải `deal_value` trừ khi bài nói rõ đó là giá trị giao dịch. |
| Ngày đăng bài | Không mặc định là ngày của sự kiện. |

### 6.4. Trạng thái xem xét của từng trường

Mỗi trường argument có một trong ba trạng thái. Công cụ hiển thị rõ từng trạng thái.

| Trạng thái | Ý nghĩa | Trong dữ liệu xuất |
|---|---|---|
| **Chưa xem xét** (`unreviewed`) | Người gán chưa quyết định trường này | Chỉ tồn tại khi bài chưa hoàn thành |
| **Có giá trị** (`filled`) | Bài có thông tin; giá trị được bôi đen từ bài | `value` + `evidence` |
| **Đã xem, không có thông tin** (`not_stated`) | Đã đọc toàn bài, không tìm thấy thông tin cho sự kiện này | `value: null`, `evidence: []` |

Quy tắc bắt buộc:

- **Không thể đánh dấu bài hoàn thành** nếu còn bất kỳ sự kiện `earnings`/`business_deal` nào có trường ở trạng thái chưa xem xét.
- `not_stated` khác với "không áp dụng": bốn loại sự kiện ngoài phạm vi không có trường argument nào.
- Không dùng chuỗi `"unknown"`, `"N/A"`, số 0 hoặc một giá trị suy đoán thay cho `not_stated`.

### 6.5. Grounding — Argument Evidence

Mỗi giá trị argument dạng trích xuất phải truy vết được về bài báo:

1. **Lấy giá trị bằng cách bôi đen** đoạn nguồn trong bài rồi gán vào trường. Giá trị (`value`) **đúng bằng** văn bản của span (`text`); không gõ tự do, không sửa chữ.
2. Span dùng chung định dạng field/start/end/text của mục 3.1, nằm ở `title` hoặc `clean_content`, là đoạn liên tục.
3. Span có thể nằm **ngoài** Event Evidence và có thể chồng lên thực thể NER, Event Evidence hoặc span argument khác. Quy tắc cấm chồng chỉ áp dụng giữa các thực thể NER.
4. Nếu cùng giá trị xuất hiện nhiều lần, chọn lần xuất hiện **gắn trực tiếp nhất với sự kiện mục tiêu** (thường là câu mô tả sự kiện hoặc câu đồng chỉ đến nó). Có thể thêm các lần xuất hiện khác có cùng văn bản làm span phụ; không bắt buộc.
5. Ranh giới argument khác ranh giới NER: argument giữ các từ làm thay đổi nghĩa như `khoảng`, `hơn`, `tăng`, `giảm` khi chúng là một phần giá trị (ví dụ `tăng 20%`, `khoảng 50 triệu USD`). Không lấy dấu câu thừa hay cả câu.
6. Khi một tên chỉ tiêu được lược ở vế sau ("doanh thu quý III đạt 100 tỷ đồng, lũy kế 9 tháng đạt 280 tỷ đồng"), cặp thứ hai dùng lại span `doanh thu` ở vế trước. Không tự viết thêm chữ.
7. Ngoại lệ không phải span: `role` (chọn trong danh sách) và `event_date` (ngày chuẩn hóa ISO, có `basis`, mục 6.8). `event_date` dựa vào `time_expression` đã được grounding.

Argument Evidence khác Event Evidence: Event Evidence trả lời *"có sự kiện này không, là loại gì, ai tham gia?"*; Argument Evidence trả lời *"giá trị này lấy ở đâu trong bài?"*.

### 6.6. Earnings — Kết quả tài chính

| Trường | Kiểu | Quy tắc |
|---|---|---|
| `company` | span | Công ty báo cáo/chủ thể của kết quả. Không dùng công ty kiểm toán, nguồn dữ liệu hoặc doanh nghiệp so sánh. |
| `reporting_period` | span | Kỳ báo cáo chính được nói rõ, giữ nguyên cách viết (`quý III/2026`, `9 tháng đầu năm`, `năm 2026`). Có thể lấy từ tiêu đề. Không suy ra kỳ từ ngày đăng. Nếu có nhiều kỳ ngang nhau hoặc không rõ kỳ chính: `not_stated`, ghi kỳ ở từng cặp. |
| `metrics` | danh sách | Các cặp chỉ tiêu – giá trị – kỳ. Một sự kiện có thể có nhiều cặp. Không có cặp nào: `not_stated`. |
| `metrics[].metric` | span | Tên chỉ tiêu nguyên văn đủ phân biệt: doanh thu, lợi nhuận sau thuế, lợi nhuận trước thuế, EPS, NIM, tỷ lệ nợ xấu, tăng trưởng tín dụng… Bắt buộc có giá trị. |
| `metrics[].value` | span | Biểu thức giá trị gắn đúng chỉ tiêu, có đơn vị hoặc dấu phần trăm như bài viết. Không tự tính. Chỉ biết tên chỉ tiêu mà không có giá trị: `not_stated`. |
| `metrics[].period` | span | Kỳ riêng của cặp nếu được nêu rõ và khác kỳ chung; nếu không: `not_stated`. Không lặp lại kỳ chung. |

Quy tắc ghép: không ghép doanh thu với số lợi nhuận; không trộn giá trị tuyệt đối với mức tăng trưởng (ghi thành hai cặp riêng khi bài nêu rõ cả hai); không nhập kế hoạch thành kết quả; số kỳ trước chỉ để so sánh không phải cặp kết quả. Khi có cả quý và lũy kế trong cùng báo cáo, giữ một sự kiện và dùng `period` cho từng cặp. Không tạo cặp từ con số không liên kết được với một chỉ tiêu; nếu không chắc chỉ tiêu nào tăng/giảm, không đoán, đặt cờ `ARG_VALUE_AMBIGUOUS`. Phần trăm hợp lệ cho argument dù không phải MONEY.

**Ví dụ:** Tiêu đề: "Alpha báo lãi quý III/2026 tăng 20%". Nội dung: "Alpha vừa công bố báo cáo tài chính. Doanh thu đạt 1.200 tỷ đồng, lợi nhuận sau thuế 150 tỷ đồng, tăng 20% so với cùng kỳ."

| Trường | Giá trị (span) | Vị trí |
|---|---|---|
| company | `Alpha` | nội dung, câu 1 |
| reporting_period | `quý III/2026` | **tiêu đề** (ngoài Event Evidence — hợp lệ) |
| metrics[0] | `Doanh thu` – `1.200 tỷ đồng` – period `not_stated` | nội dung |
| metrics[1] | `lợi nhuận sau thuế` – `150 tỷ đồng` – `not_stated` | nội dung |
| metrics[2] | `lợi nhuận sau thuế` (dùng lại span) – `tăng 20%` – `not_stated` | nội dung |

### 6.7. Business deal — Giao dịch/hợp tác

| Trường | Kiểu | Quy tắc |
|---|---|---|
| `parties` | danh sách | Các bên trực tiếp giao dịch. Có thể gồm tổ chức hoặc cá nhân được nêu tên, kể cả không phải COMPANY. Đây là argument, không thay đổi participant của core. Không xác định được bên nào: `not_stated`. |
| `parties[].name` | span | Tên hoặc cách gọi cụ thể nguyên văn; không tự định danh bên vô danh. |
| `parties[].role` | danh mục | `actor`, `counterparty`, `affected`, `other`, hoặc `null` (đã xem nhưng không đủ căn cứ). |
| `deal_object` | span | Đối tượng, tài sản, dịch vụ hoặc mục đích cụ thể của giao dịch. Cụm ngắn đủ nghĩa; không dùng chung chung như "hợp tác" khi bài không nêu đối tượng. |
| `deal_value` | span | Tổng giá trị giao dịch hoặc khoản tiền được mô tả rõ là giá trị giao dịch, giữ từ chỉ xấp xỉ nếu có. |
| `time_expression` | span | Cụm thời gian nguyên văn gắn trực tiếp với hành động giao dịch đang xét. |
| `event_date` | ngày ISO | `YYYY-MM-DD` khi xác định được ngày chính xác của hành động; kèm `basis` (mục 6.8). Không đủ căn cứ: `not_stated`. |

| Role | Cách sử dụng |
|---|---|
| `actor` | Bên thực hiện hành động trung tâm được nêu (bên mua/đầu tư/ký/phát hành/cho vay, tùy câu). |
| `counterparty` | Bên đối tác của hành động trung tâm, được xác định rõ (bên bán/nhận đầu tư/đối tác ký/bên vay). |
| `affected` | Bên được nêu là đối tượng chịu tác động trực tiếp của giao dịch (ví dụ công ty có cổ phần được chuyển nhượng), không chỉ là doanh nghiệp liên quan chung. Không biểu thị tác động tốt/xấu. |
| `other` | Bên có vai trò khác được nêu rõ nhưng không thuộc ba loại trên (ví dụ đơn vị tư vấn, bảo lãnh được nêu là bên của giao dịch). |
| `null` | Đã xem nhưng không đủ căn cứ phân biệt vai trò. Không dùng `other` thay cho không biết. |

Câu đối xứng như "Alpha và Beta cùng ký thỏa thuận": nếu không xác định được bên nào là actor, để role của cả hai là `null`; không gán theo thứ tự tên. "Alpha mua cổ phần của Beta từ Gamma": Alpha `actor`, Gamma `counterparty`, Beta `affected` nếu bài xác nhận Beta là đối tượng trực tiếp. Không tạo thêm taxonomy vai trò ngành.

Không dùng vốn điều lệ, doanh thu, giá trị tài sản, giá cổ phiếu hoặc khoản tiền của giao dịch khác làm `deal_value`. Có nhiều con số mà không xác định được giá trị chính: `not_stated` và cờ `ARG_VALUE_AMBIGUOUS`. Không tự cộng các khoản tiền. Ngày ký, ngày công bố, ngày dự kiến hoàn tất là các mốc khác nhau; lấy mốc của hành động đang gán.

Giao dịch cá nhân: "Ông An mua 100.000 cổ phiếu Alpha từ bà Bình." Nếu là sự kiện cụ thể có ý nghĩa thì là `business_deal`; participants của core rỗng khi Alpha không trực tiếp giao dịch; parties gồm `An` (`actor`) và `Bình` (`counterparty`); `100.000 cổ phiếu Alpha` là `deal_object`, không phải giá trị tiền.

### 6.8. Thời gian và ngày

- `time_expression` là span nguyên văn (`Ngày 25/12/2026`, `hôm qua`, `tháng 12/2026`).
- `event_date` chỉ điền khi `time_expression` đã có giá trị và xác định được ngày chính xác.
- `basis` = `explicit` khi `time_expression` chứa đủ ngày/tháng/năm, hoặc ngày/tháng mà năm rõ từ chính bài; `basis` = `relative_to_published_at` khi ngày được tính từ cụm tương đối (`hôm qua`, `sáng nay`) và `published_at` chính xác, quan hệ thời gian không mơ hồ.
- Cụm đồng chỉ như `Cùng ngày`, `cùng thời điểm` trỏ tới một ngày chính xác đã nêu trong bài: `time_expression` là chính cụm đó, `event_date` là ngày được đồng chỉ, `basis` = `explicit`. Nếu không rõ cụm trỏ tới mốc nào: `not_stated`.
- Chỉ có tháng, quý hoặc năm: giữ `time_expression`, `event_date` là `not_stated`. Không tự tạo ngày đầu/cuối tháng.
- Không chắc: `not_stated` và cờ `ARG_DATE_AMBIGUOUS`.

### 6.9. Định dạng `argument_annotations.jsonl`

File core vẫn dùng schema v0.4. File argument có **một dòng cho mỗi sự kiện** `earnings`/`business_deal`, kể cả khi mọi trường là `not_stated`.

Văn bản minh họa — tiêu đề: "Alpha ký hợp đồng cung cấp hệ thống lưu trữ cho Beta"; nội dung: "Ngày 25/12/2026, Alpha ký hợp đồng với Beta cung cấp hệ thống lưu trữ.⏎Theo công bố, giá trị hợp đồng là 100 tỷ đồng." Event Evidence là câu đầu tiên; giá trị hợp đồng nằm ở câu sau (ngoài Event Evidence).

```json
{
  "schema_version": "argument-annotation-v0.5-draft.2",
  "article_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "event_uid": "ev_3f9c2a71d0b4",
  "event_index": 0,
  "event_type": "business_deal",
  "core_event_sha256": "<sha256 của đối tượng sự kiện core tương ứng>",
  "arguments": {
    "parties": {"status": "filled", "items": [
      {"name": {"status": "filled", "value": "Alpha",
                "evidence": [{"field": "clean_content", "start": 17, "end": 22, "text": "Alpha"}]},
       "role": "actor"},
      {"name": {"status": "filled", "value": "Beta",
                "evidence": [{"field": "clean_content", "start": 39, "end": 43, "text": "Beta"}]},
       "role": "counterparty"}
    ]},
    "deal_object": {"status": "filled", "value": "hệ thống lưu trữ",
                    "evidence": [{"field": "clean_content", "start": 53, "end": 69, "text": "hệ thống lưu trữ"}]},
    "deal_value": {"status": "filled", "value": "100 tỷ đồng",
                   "evidence": [{"field": "clean_content", "start": 105, "end": 116, "text": "100 tỷ đồng"}]},
    "time_expression": {"status": "filled", "value": "Ngày 25/12/2026",
                        "evidence": [{"field": "clean_content", "start": 0, "end": 15, "text": "Ngày 25/12/2026"}]},
    "event_date": {"status": "filled", "value": "2026-12-25", "basis": "explicit"}
  },
  "flags": []
}
```

Trường `not_stated` được ghi là `{"status": "not_stated", "value": null, "evidence": []}`; danh sách không có phần tử là `{"status": "not_stated", "items": []}`. Bản ghi earnings có `company`, `reporting_period`, `metrics` (mỗi phần tử có `metric`, `value`, `period`, đều là trường span).

**Liên kết với core:**

- `event_uid` là khóa nội bộ ổn định do công cụ sinh khi tạo sự kiện. Nó không đổi khi thêm, xóa hoặc đổi thứ tự sự kiện và không nằm trong JSON core. Manifest liệt kê `event_uids` theo đúng thứ tự sự kiện trong core.
- `event_index` là vị trí của sự kiện trong bản core đã xuất cùng lượt, chỉ để đọc thuận tiện. `core_event_sha256` là hash của đối tượng sự kiện core; nếu core đổi mà argument không được xem lại, kiểm tra sẽ phát hiện.
- `event_uid` **không** dùng để ghép sự kiện giữa hai annotator. Khi so sánh A với B hoặc mô hình với Gold, ghép sự kiện trước theo quy tắc của core, rồi mới so argument.

**Kiểm tra tính nhất quán (validator):**

1. Mỗi sự kiện `earnings`/`business_deal` trong core có đúng một bản ghi argument; không có bản ghi cho loại khác hoặc `event_uid` không tồn tại.
2. `event_type`, `event_index`, `core_event_sha256` khớp với core đã xuất.
3. Bài hoàn thành không còn trường `unreviewed`.
4. Trường `filled` có `value` khác rỗng và ít nhất một span; mọi span thỏa `source[start:end] == text` và `text == value`.
5. Trường `not_stated` có `value: null` và không có span.
6. `role` thuộc danh mục hoặc `null`; `event_date` là ngày ISO hợp lệ, có `basis`, và chỉ có khi `time_expression` là `filled`.
7. Mỗi phần tử `metrics` có `metric` là `filled`; mỗi phần tử `parties` có `name` là `filled`.
8. Cờ thuộc danh sách ở mục 8.4.

## 7. Ví dụ khó

### 7.1. Argument nằm ngoài Event Evidence

Nội dung: "Beta vừa ký hợp đồng EPC với Alpha để xây dựng nhà máy điện mặt trời. (…hai đoạn về thị trường…) Theo lãnh đạo Beta, tổng giá trị hợp đồng khoảng 50 triệu USD, thời gian thực hiện 18 tháng."

- Core: một `business_deal`, participants `Beta`, `Alpha`, Event Evidence là câu đầu.
- Argument: `deal_value` = `khoảng 50 triệu USD` (span ở đoạn cuối, ngoài Event Evidence — **hợp lệ** vì "tổng giá trị hợp đồng" đồng chỉ rõ đến hợp đồng EPC); `deal_object` = `xây dựng nhà máy điện mặt trời`; `18 tháng` là thời gian thực hiện, **không** phải `time_expression` của hành động ký.
- NER: MONEY vẫn là `50 triệu USD` (bỏ `khoảng`); argument giữ `khoảng 50 triệu USD`.

### 7.2. Một bài có nhiều sự kiện dễ nhầm argument

Nội dung: "Ngày 20/12, Alpha ký hợp đồng cung cấp thiết bị trị giá 100 tỷ đồng với Beta. Trước đó, vào tháng 6/2026, Alpha và Gamma đã ký thỏa thuận hợp tác trị giá 20 triệu USD để phát triển phần mềm. Theo Alpha, hợp đồng với Beta sẽ được thanh toán trong 3 năm." (`published_at` năm 2026.)

Nếu cả hai thỏa thuận được trình bày như sự kiện (mục 5.4), có hai `business_deal`:

| Trường | Sự kiện 1 (Alpha – Beta) | Sự kiện 2 (Alpha – Gamma) |
|---|---|---|
| parties | `Alpha` actor; `Beta` counterparty | `Alpha` null; `Gamma` null (câu đối xứng "Alpha và Gamma đã ký") |
| deal_object | `thiết bị` | `phát triển phần mềm` |
| deal_value | `100 tỷ đồng` | `20 triệu USD` |
| time_expression | `Ngày 20/12` | `tháng 6/2026` |
| event_date | `2026-12-20`, basis `explicit`, vì năm 2026 rõ từ chính bài (`tháng 6/2026`, "Trước đó"); nếu năm không rõ thì `not_stated` | `not_stated` (chỉ có tháng) |

Lỗi thường gặp: gán `20 triệu USD` cho sự kiện 1 vì cùng có Alpha; lấy `3 năm` làm thời gian của sự kiện 1 (đó là thời hạn thanh toán, không phải thời điểm ký).

Nếu thỏa thuận với Gamma chỉ là chi tiết lịch sử tình cờ (không phải sự kiện theo mục 5.4), bài chỉ có sự kiện 1; các giá trị của thỏa thuận Gamma không được đưa vào sự kiện 1.

### 7.3. Báo cáo tài chính có số liệu so sánh và kế hoạch

"Quý III/2026, Alpha lãi sau thuế 150 tỷ đồng, cùng kỳ năm trước lãi 120 tỷ đồng. Năm 2026, Alpha đặt kế hoạch lợi nhuận 600 tỷ đồng. Sau 9 tháng, tỷ lệ hoàn thành kế hoạch đạt 70%."

- Một `earnings`: `reporting_period` = `Quý III/2026`; metrics: (`lãi sau thuế`, `150 tỷ đồng`, period `not_stated`) và (`tỷ lệ hoàn thành kế hoạch`, `70%`, period `9 tháng`).
- **Không** ghi `120 tỷ đồng` (kỳ trước để so sánh) và **không** ghi `600 tỷ đồng` như kết quả đã đạt. Nếu bài báo trình bày việc thông qua kế hoạch như một sự kiện riêng, kế hoạch đó là một `earnings` riêng.

### 7.4. Thiếu thông tin

"Alpha và Beta công bố thỏa thuận hợp tác." → parties `Alpha`, `Beta` với role `null`; `deal_object`, `deal_value`, `time_expression`, `event_date` đều `not_stated`. Không dùng "hợp tác" làm đối tượng.

### 7.5. Ngày tương đối

Bài đăng `2026-12-26 09:30`: "Hôm qua, Alpha ký hợp đồng với Beta." → `time_expression` = `Hôm qua`; `event_date` = `2026-12-25`, basis `relative_to_published_at`. Nếu bài là bản tổng hợp, không rõ "hôm qua" tính từ thời điểm nào: `event_date` `not_stated`, cờ `ARG_DATE_AMBIGUOUS`.

### 7.6. Ví dụ tổng hợp cho Core

| Văn bản minh họa | Kết quả theo guideline |
|---|---|
| Alpha công bố doanh thu quý III tăng 20%, lợi nhuận đạt 150 tỷ đồng. | Một earnings. Không tách doanh thu/lợi nhuận; MONEY là 150 tỷ đồng. Argument chứa các cặp chỉ tiêu – giá trị. |
| Alpha mong muốn đạt doanh thu 1.000 tỷ đồng vào 2030. | NER vẫn gán Alpha và số tiền; không event nếu chỉ là mong muốn. |
| ĐHĐCĐ Alpha thông qua kế hoạch lợi nhuận 1.000 tỷ đồng năm 2027. | Một earnings do kế hoạch đã được thông qua; metric `kế hoạch lợi nhuận`. |
| Alpha ký hai hợp đồng riêng với Beta và Gamma. | Hai deal nếu bài xác nhận hai giao dịch phân biệt; nếu là một thỏa thuận ba bên thì một deal. |
| Alpha tiếp tục là đối tác phân phối của Beta. | Không deal nếu không có diễn biến mới. |
| Alpha gia hạn hợp đồng với Beta. | Một business_deal. |
| Cơ quan quản lý phê duyệt thương vụ mua lại Beta của Alpha. | Một legal_regulatory; không tự thêm deal/hoàn tất nếu bài chỉ nêu phê duyệt. Không có argument. |
| Alpha hoàn tất mua lại Beta, nắm quyền kiểm soát. | Một corporate_change; không có argument. |
| Alpha triển khai chương trình giảm lãi suất cho khách hàng. | Một product_operations nếu chương trình cụ thể. |
| Fed chính thức tăng lãi suất; NHNN bơm thanh khoản trên thị trường mở. | Hai event độc lập: legal_regulatory và other; không COMPANY cho hai ngân hàng trung ương. |
| GDP ở mức X, xuất khẩu đạt Y (chỉ mô tả tình trạng). | Không event độc lập chỉ vì có số liệu. |
| Chỉ số VN-Index tăng mạnh trong phiên hôm nay, là nội dung chính của bài. | Một other; VN-Index không phải COMPANY; participant có thể rỗng. |
| Theo Công ty Gamma, Alpha đã ký hợp đồng với Beta. | Gamma có thể là COMPANY nhưng không phải participant hay party của deal; Alpha/Beta là các bên trực tiếp. |
| Alpha được trao giải doanh nghiệp xuất sắc. | Một other nếu là giải thưởng cho công ty. |
| Chủ tịch Alpha nhận giải thưởng cá nhân. | Không tự gán event doanh nghiệp. |
| Bài báo bị cắt giữa câu và không xác định đủ sự kiện. | Gán những gì có căn cứ, đặt cờ chất lượng; không coi như bài zero-event đáng tin cậy. |

## 8. Quy trình gán nhãn độc lập và bảo toàn dữ liệu

### 8.1. Dữ liệu và lấy mẫu

- **Main (150 bài):** lấy mẫu ngẫu nhiên phân tầng theo nguồn (30 bài mỗi nguồn trong 5 nguồn) và theo leakage group, seed 42, không tách group, không chọn theo điểm mô hình, nhãn cũ hay độ khó. Danh sách ID, seed và cấu hình được lưu trong repository (`experiments/outputs/annotation_v2/sampling_seed42/`).
- **Pilot (15 bài):** ngoài 150 bài và ngoài các group của chúng; được chọn có chủ đích để đa dạng độ dài, có bài không sự kiện, nhiều sự kiện, participant rỗng, `earnings` và `business_deal`.
- Các bài cùng sự kiện (cùng leakage group) luôn nằm cùng phía. Việc chia Train/Dev/Test V2 chưa được chốt.
- Pilot chỉ có 15 bài, nhỏ hơn phạm vi pilot argument 50–100 bài theo góp ý của giảng viên; không phải bài nào cũng có sự kiện `earnings`/`business_deal`. Việc có bổ sung một pilot argument riêng ngoài Gold Test (và ngoài leakage group của Gold Test) hay không là **quyết định của owner** (mục 12).

### 8.2. Trước khi gán

- Mỗi annotator dùng **bản công cụ riêng** trên máy của mình với một mã annotator cố định (`annotator_a`, `annotator_b`). Không dùng chung thư mục kết quả hay cơ sở dữ liệu.
- Hai người chỉ nhận văn bản gốc, metadata cần thiết, guideline và giao diện rỗng: không có nhãn cũ, prelabel, prediction, độ tin cậy hay nhãn của người kia. Không dùng AI gợi ý nhãn.
- Làm bài mẫu giả định trong công cụ để làm quen, sau đó làm Pilot. Sau Pilot: đo agreement, rà bất đồng, làm rõ quy tắc, chốt schema/validator và freeze guideline. Nếu sửa quy tắc, tạo phiên bản mới; kết quả đã thảo luận không được tính là agreement độc lập.

### 8.3. Gán chính thức

- Cả hai gán cùng danh sách 150 bài, không chia đôi, đủ ba phần NER, Core và Argument.
- Giữ riêng bộ nhãn A và B (mỗi bộ gồm Core và Argument), manifest của từng người, thời gian, phiên bản guideline và cờ. Người gán từng xem bài/nhãn cũ phải ghi nhận giới hạn khả năng làm mù hoàn toàn; không cố nhớ hoặc tra lại nhãn cũ.
- Không trao đổi đáp án trong khi gán. Vướng mắc thì ghi vào ghi chú của bài; chỉ thay guideline theo quy trình kiểm soát phiên bản.
- Trước khi huấn luyện V2: loại toàn bộ group của tập Test khỏi Train/Dev V2 và không dùng checkpoint từng học các bài/group đó. Tập gán lại từ corpus cũ có Gold mới nhưng không hoàn toàn mới với nghiên cứu V1.

### 8.4. Metadata và cờ rà soát

Manifest lưu `article_id`, phiên bản bài, hash văn bản, mã annotator, nguồn nhãn (`human_independent`), phiên bản và hash guideline, phiên bản công cụ, thời gian, trạng thái, `event_uids`, vị trí Event Evidence, hash core, ghi chú và cờ. Không khai metadata tự bịa.

Cờ cấp bài: `SOURCE_TRUNCATED`, `SOURCE_GARBLED`, `SOURCE_PLACEHOLDER`, `ENTITY_AMBIGUOUS`, `SPAN_AMBIGUOUS`, `EVENT_CENTRALITY_AMBIGUOUS`, `EVENT_SPLIT_MERGE`, `PARTICIPANT_AMBIGUOUS`, `EVIDENCE_AMBIGUOUS`.  
Cờ cấp argument: `ARG_ROLE_AMBIGUOUS`, `ARG_VALUE_AMBIGUOUS`, `ARG_DATE_AMBIGUOUS`, `ARG_EVENT_ATTACHMENT_AMBIGUOUS`.

Cờ là ghi chú, không phải nhãn đích. Bài lỗi nguồn hoặc bất đồng chưa xử lý không mặc nhiên là Gold đủ tin cậy; ghi rõ bài bị loại và lý do. Trạng thái bài: `not_started`, `in_progress`, `completed`; có thể bật thêm `needs_review`.

## 9. Độ đồng thuận, thống nhất nhãn và đánh giá chất lượng

### 9.1. Độ đồng thuận trước khi thống nhất (IAA)

Lưu cả hai bộ nhãn gốc và tính chỉ số bằng code trước khi hai người xem kết quả của nhau. F1 dùng `2 × số mục khớp / (số mục của A + số mục của B)`, với quy tắc ghép đã chốt. Báo số lượng mẫu, số khớp, không khớp, micro F1 và F1 từng nhóm. Mẫu số bằng 0 thì báo N/A, không tự cho F1 = 100%.

| Thành phần | Chỉ số và cách đo |
|---|---|
| NER | Strict Entity F1: trùng article, field, start, end, label. Báo F1 từng nhãn. |
| Event Detection | F1 sau ghép sự kiện một-một theo evidence, chưa yêu cầu trùng event type. |
| Event Type | Typed Event F1 theo eval-v3 với điều kiện evidence đạt ngưỡng và cùng loại; báo từng event type. |
| Participant | F1 trên các event đã ghép và F1 end-to-end theo quy tắc đối chiếu chuỗi của evaluator hiện tại. |
| Evidence | Exact match/overlap trên cặp event đã ghép; ghi rõ độ đo và mẫu số. |
| Argument | Trên các cặp sự kiện đã ghép và cùng loại: F1 từng trường và micro F1. Báo hai mức: **value match** (so giá trị) và **grounded match** (giá trị và span cùng vị trí). `not_stated`–`not_stated` không tính là TP; một phía có giá trị, phía kia `not_stated` là không khớp. Party–role so theo cặp (name, role) và báo riêng việc nhận diện party; earnings so theo bộ (metric, value, period) ghép một-một. `event_date` so theo ngày ISO. |

Đối với core, tái sử dụng evaluator `eval-v3` để bảo toàn định nghĩa, ngưỡng và matching. Nếu cần phép ghép đối xứng cho IAA khác evaluator chính thức, báo riêng, không sửa kết quả V1. Quy tắc chuẩn hóa (số tiền, ngày, khoảng trắng) phải freeze trước khi đo; không tự coi hai giá trị khác nhau là đồng nghĩa khi chưa có quy tắc. Bốn loại ngoài phạm vi không vào mẫu số argument. Báo argument cả trên sự kiện đã ghép (Part II) và end-to-end (Part III): sự kiện thiếu làm mất argument Gold tương ứng, sự kiện thừa sinh argument sai.

### 9.2. Adjudication — Thống nhất nhãn

Sau khi đo IAA và lưu snapshot, hai người cùng đọc từng bất đồng: thiếu/thừa span, sai ranh giới, sai nhãn, thiếu/thừa event, split/merge, sai loại, participant, evidence hoặc argument. Thống nhất dựa trên guideline và văn bản, ghi lựa chọn của từng người, quyết định cuối và lý do. Không thống nhất được thì đánh dấu unresolved, xin giảng viên hỗ trợ nếu cần; không mặc định một người luôn đúng. Xuất Gold riêng, không sửa nhãn A/B gốc.

### 9.3. Audit nhãn lịch sử

| So sánh | Mục đích |
|---|---|
| A vs B | IAA trước adjudication |
| Nhãn V1 (owner đã gán và rà soát) vs Gold V2 | Chất lượng bộ nhãn V1 trên đúng mẫu đã chọn, cho các trường tương thích |
| Nhãn tự động lịch sử vs Gold V2 | Chỉ khi còn bản gốc tương ứng |
| Gán nhãn tự động mới vs Gold V2 | Chỉ khi cần, sau khi guideline freeze, tách khỏi phép đo lịch sử |

Chỉ so sánh các trường tương thích giữa các phiên bản; không phạt bản V1 vì không có argument. Kết quả trên 150 bài chỉ ước lượng chất lượng quy trình nhãn của phần còn lại, không xác định lỗi từng bài Train.

### 9.4. Khi nào mới cho mô hình gán lại?

Chỉ sau khi freeze guideline, trên mẫu mù, với prompt/model/version cố định; so sánh với Gold sau khi xuất prediction. Nếu dùng Gold để cải tiến prompt, mẫu đó trở thành dữ liệu phát triển. Không mặc định gán lại toàn bộ 1.150 bài. Không đưa nhãn Gold vào Train/Dev.

## 10. Checklist trước khi hoàn thành một bài

- [ ] Đọc đủ tiêu đề và nội dung đến hết bài; không thay đổi văn bản nguồn.
- [ ] Gán đủ mọi lần xuất hiện của bốn nhãn NER, offset đúng, không chồng lấn.
- [ ] Đã xem xét cả sự kiện chính và phụ; không gán số liệu nền, dự báo hoặc quan hệ cũ thành sự kiện.
- [ ] Mỗi event có đúng một loại, không trùng hoặc tách/gộp sai.
- [ ] Participant là COMPANY trực tiếp liên quan, khớp tên nguyên văn.
- [ ] Event Evidence nguyên văn, đủ xác định sự kiện, không kéo dài chỉ để chứa argument.
- [ ] Mọi sự kiện `earnings`/`business_deal` đã xem xét **hết** các trường argument (không còn "chưa xem xét").
- [ ] Mỗi giá trị argument được bôi đen từ bài, thuộc đúng sự kiện; không lấy từ sự kiện khác, số kỳ trước, kế hoạch hay thông tin bên ngoài.
- [ ] Trường không có thông tin là "đã xem, không có thông tin"; role không rõ là `null`; ngày chỉ điền khi chính xác.
- [ ] Bài không thực thể/không sự kiện đã được xác nhận rõ.
- [ ] Đã xem cảnh báo của công cụ và ghi chú/cờ cho điểm chưa chắc; validator đạt không có nghĩa nhãn đã đúng ngữ nghĩa.
- [ ] Không xem nhãn cũ, prediction hoặc nhãn của người còn lại.

## 11. Đầu ra và quản lý phiên bản

Công cụ xuất riêng cho Pilot và Main, trong thư mục `annotations/<annotator>/<pilot|main>/exports/<thời điểm>/`: `annotations.jsonl`, `argument_annotations.jsonl`, `annotation_manifest.jsonl`, `annotation_progress.json`, `review_notes.jsonl`, `validation_report.json`, `SHA256SUMS`. Nộp thư mục xuất mới nhất của mỗi dataset.

Nhãn người gán, văn bản bài báo và ZIP chứa dữ liệu chỉ lưu local hoặc trong kho nội bộ được phép truy cập; không đưa lên repository công khai. Các tệp tổng hợp không chứa nội dung bài báo có thể đưa vào repository theo quy định hiện có.

Trước khi freeze v0.5: hoàn thành Pilot; chốt các quyết định ở mục 12; tạo bản ghi phiên bản/hash cho guideline, schema core, schema argument, validator và protocol chấm. Giữ nguyên các guideline v0.2/v0.3/v0.4, phụ lục, schema và manifest cũ; không sửa file đã freeze.

## 12. Các quyết định cần owner duyệt trước khi freeze

1. **Pilot argument:** Pilot 15 bài nhỏ hơn phạm vi 50–100 bài. Có bổ sung pilot argument riêng (ngoài Gold Test và ngoài group của nó) hay không.
2. **Định dạng trường argument** có trạng thái (`filled` / `not_stated`, `unreviewed` chỉ trong lúc làm) và span bắt buộc cho mọi giá trị trích xuất.
3. **`value` = `text` của span** (không gõ tự do), kể cả khi giá trị bị lược; tên chỉ tiêu được dùng lại span ở vế trước.
4. **`event_date` kèm `basis`** (`explicit`, `relative_to_published_at`); chỉ điền khi `time_expression` có giá trị.
5. **Kế hoạch trong bài kết quả** (mục 7.3): không là kết quả; chỉ ghi tỷ lệ hoàn thành nếu bài nêu rõ.
6. **Cờ mới** `ARG_EVENT_ATTACHMENT_AMBIGUOUS`; bỏ `ARG_OUTSIDE_EVIDENCE` (công cụ tự tính vị trí trong/ngoài Event Evidence).
7. **Protocol chấm argument**: hai mức value match / grounded match, quy tắc chuẩn hóa, báo cáo Part II và Part III.
8. Role `null` cho câu đối xứng; cho phép party không phải COMPANY.

## 13. Tài liệu tham khảo

**Nghiên cứu làm cơ sở cho giao thức Argument** (đã đối chiếu trang ACL Anthology ngày 01/01/2027):

1. Shun Zheng, Wei Cao, Wei Xu, Jiang Bian. 2019. *Doc2EDAG: An End-to-End Document-level Framework for Chinese Financial Event Extraction.* EMNLP-IJCNLP 2019, trang 337–346. https://aclanthology.org/D19-1032/ — trích xuất sự kiện cấp văn bản trên thông báo tài chính tiếng Trung, thiết kế không dùng trigger để đơn giản hóa việc gán nhãn cấp văn bản; nêu hai thách thức: argument phân tán ở nhiều câu và nhiều sự kiện cùng tồn tại trong một văn bản.
2. Sha Li, Heng Ji, Jiawei Han. 2021. *Document-Level Event Argument Extraction by Conditional Generation.* NAACL-HLT 2021, trang 894–908. https://aclanthology.org/2021.naacl-main.69/ — trích xuất argument cấp văn bản bằng sinh có điều kiện theo mẫu sự kiện; giới thiệu bộ WikiEvents; chỉ ra rằng trích xuất cấp câu cho kết quả thiếu thông tin.
3. Runxin Xu, Peiyi Wang, Tianyu Liu, Shuang Zeng, Baobao Chang, Zhifang Sui. 2022. *A Two-Stream AMR-enhanced Model for Document-level Event Argument Extraction* (TSAR). NAACL-HLT 2022, trang 5025–5036. https://aclanthology.org/2022.naacl-main.370/ — nêu hai khó khăn: phụ thuộc xa giữa sự kiện và argument qua nhiều câu, và ngữ cảnh gây nhiễu. Lưu ý: TSAR dùng trigger; dự án chỉ tham khảo hai khó khăn trên, không dùng trigger.
4. Wanlong Liu, Li Zhou, DingYi Zeng, Yichen Xiao, Shaohuan Cheng, Chen Zhang, Grandee Lee, Malu Zhang, Wenyu Chen. 2024. *Beyond Single-Event Extraction: Towards Efficient Document-Level Multi-Event Argument Extraction.* Findings of ACL 2024, trang 9470–9487. https://aclanthology.org/2024.findings-acl.564/ — chỉ ra việc xử lý từng sự kiện tách rời bỏ qua mối liên hệ giữa các sự kiện trong cùng văn bản; cơ sở cho quy tắc gắn argument đúng sự kiện khi bài có nhiều sự kiện (mục 6.3, 7.2).
5. Shaden Shaar, Wayne Chen, Maitreyi Chatterjee, Barry Wang, Wenting Zhao, Claire Cardie. 2025. *Are Triggers Needed for Document-Level Event Extraction?* Transactions of the ACL, tập 13, trang 1560–1577. https://aclanthology.org/2025.tacl-1.71/ — so sánh mô hình dùng trigger có chất lượng khác nhau (người gán, LLM sinh, từ khóa, ngẫu nhiên); cho thấy lợi ích của trigger phụ thuộc đặc điểm bộ dữ liệu, như số sự kiện mỗi văn bản. Dự án không coi đây là kết luận rằng trigger luôn không cần thiết.

Các nghiên cứu trên dùng bộ dữ liệu, ngôn ngữ và định nghĩa khác dự án; chúng là cơ sở cho hướng thiết kế, không phải bằng chứng rằng giao thức này cho kết quả tốt trên dữ liệu của dự án.

**Tài liệu nội bộ đã hợp nhất** (giữ nguyên, không sửa): `ANNOTATION_GUIDELINES_v0.4.md`, `ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md`, `EFFECTIVE_v0.4-rev1+add1.json`, `ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md` (§3.3, enum vai trò và ngày), `schemas/article_annotation_v0.4.schema.json`; góp ý của giảng viên ngày 28 và 30/12/2026.

## Phụ lục A. Lịch sử thay đổi

| Phiên bản | Ngày | Thay đổi |
|---|---|---|
| v0.5 (bản đầu, "v0.5-pilot") | 01/01/2027 | Hợp nhất v0.4-rev1+add1 và v0.3 §3.3; đề xuất argument evidence-only, sidecar liên kết bằng `event_index`, argument tùy chọn trên pilot argument riêng. Lưu tại `ANNOTATION_GUIDELINES_v0.5-initial_vi.md` (SHA-256 `88e75831645912178fef1c15d598387412bc970740104b110fe997f151855312`). |
| v0.5-draft.2 | 01/01/2027 | Theo quyết định owner: Argument bắt buộc cho mọi `earnings`/`business_deal` trên cùng 150 bài Main và 15 bài Pilot; bỏ evidence-only, áp dụng trích xuất cấp bài báo có điều kiện theo sự kiện; phân biệt Event Evidence và Argument Evidence; grounding bằng span cho mọi giá trị; ba trạng thái trường; liên kết bằng `event_uid`; validator và checklist mới; Argument thuộc Experiment B Part II; bổ sung tài liệu tham khảo. Quy tắc NER và Core giữ nguyên. Chi tiết: `ANNOTATION_GUIDELINES_v0.5_CHANGELOG_vi.md`. |
