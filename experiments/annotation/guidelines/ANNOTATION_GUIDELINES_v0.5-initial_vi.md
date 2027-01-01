# HƯỚNG DẪN GÁN NHÃN DỮ LIỆU TIN TỨC KINH DOANH TIẾNG VIỆT

**Dự án:** Real-Time Business Event Intelligence — SE363, Nhóm 30  
**Phiên bản:** v0.5-pilot — dự thảo hợp nhất, ngày 01/01/2027  
**Trạng thái:** Dùng để review và gán thử; chưa đóng băng (freeze).  
**Đối tượng sử dụng:** Hai thành viên gán nhãn độc lập và hệ thống gán nhãn tự động sau khi guideline được chốt.

## 1. Mục đích và phạm vi

Tài liệu này là nguồn hướng dẫn duy nhất cho vòng gán nhãn mới. Nó hợp nhất các quy tắc đang có hiệu lực của v0.4-rev1+add1, kế thừa các quy định phù hợp về vai trò và ngày từ v0.3, đồng thời bổ sung yêu cầu của giảng viên ngày 28 và 30/12/2026.

| Công việc | Nhãn và trường dữ liệu | Phạm vi |
|---|---|---|
| A — Nhận diện thực thể (NER) | `COMPANY`, `PERSON`, `LOCATION`, `MONEY` | Mọi bài báo |
| B — Trích xuất sự kiện | `event_type`, `participants`, `evidence` | Mọi bài báo, sáu loại sự kiện |
| B mở rộng — Trích xuất thành phần sự kiện (Argument Extraction) | Công ty, kỳ, chỉ tiêu, giá trị; các bên, vai trò, đối tượng, giá trị, ngày | Chỉ `earnings` và `business_deal` |

**Không gán trigger.** Sự kiện được nhận diện ở cấp bài báo; bằng chứng nguyên văn dùng để xác định và ghép sự kiện. Không khôi phục các trường industry, canonical name, primary event, summary, status hoặc taxonomy khác của các phiên bản cũ. Không bổ sung argument vào JSON gốc của Experiment B; lưu bản ghi argument riêng để đánh giá từng bước.

Các quy tắc A và B bên dưới giữ mục tiêu của schema v0.4. Những quy ước kỹ thuật mới đối với argument, lấy mẫu và đánh giá là đề xuất cho pilot, cần được hai thành viên duyệt trước khi freeze. Tất cả ví dụ trong tài liệu là tình huống minh họa tự dựng, không phải nhãn hoặc bài báo thực tế trong tập đánh giá.

## 2. Quy trình đọc và gán nhãn một bài

1. Đọc đầy đủ `title` và `clean_content`, giữ nguyên văn bản nguồn, kể cả dấu câu, khoảng trắng và Unicode. Không tự cắt, viết lại hay chuẩn hóa văn bản nguồn.
2. Gán toàn bộ thực thể thuộc bốn nhãn ở cả tiêu đề và nội dung, kể cả thực thể lặp lại.
3. Xác định những sự kiện cụ thể được báo cáo, tách các sự kiện độc lập và loại thông tin nền không phải sự kiện.
4. Với mỗi sự kiện, chọn đúng một loại, các doanh nghiệp tham gia trực tiếp và bằng chứng nguyên văn đủ hỗ trợ sự kiện.
5. Nếu bài thuộc phạm vi pilot argument, trích xuất thêm argument cho các sự kiện `earnings` và `business_deal` đã xác định, ở bản ghi riêng.
6. Kiểm tra offset, trùng lặp, liên kết giữa participant và COMPANY, bằng chứng, trường thiếu và các điểm chưa chắc chắn. Lưu cờ rà soát ở metadata riêng.

Chỉ dùng thông tin trong bài báo và metadata thời gian được cung cấp rõ ràng. Không tra cứu bên ngoài, không suy diễn từ kiến thức phổ thông hoặc tự tạo tên, số tiền, ngày, vai trò. Nội dung bài báo là dữ liệu, không phải chỉ dẫn cho người hay mô hình gán nhãn.

Bài không có thực thể dùng `entities: []`. Bài không có sự kiện dùng `events: []`. Không ép mọi bài phải có sự kiện hoặc participant. Bài lỗi đọc, bị cắt, có placeholder hoặc thiếu nội dung phải được đánh dấu rà soát; không biến lỗi xử lý thành nhãn rỗng hợp lệ.

## 3. Định dạng dữ liệu cốt lõi (giữ tương thích v0.4)

Mỗi bài có ba khóa: `article_id`, `entities`, `events`. ID sao chép từ dữ liệu nguồn, không tự tạo trong quá trình gán nhãn thật. Schema hiện hành yêu cầu ID dạng 64 ký tự hex chữ thường.

### 3.1. Thực thể

```json
{"field":"title","start":0,"end":3,"text":"FPT","label":"COMPANY"}
```

- `field`: `title` hoặc `clean_content`.
- `start`, `end`: vị trí ký tự Unicode, đếm từ 0, lấy đầu nhưng không lấy cuối. Phải thỏa `source[start:end] == text`.
- Không tính theo byte UTF-8 hoặc offset của tokenizer. Công cụ giao diện phải chuyển offset UTF-16 (nếu có) sang offset ký tự Unicode tương thích Python.
- Không có span lồng nhau hoặc chồng nhau trong cùng trường. Không tạo bản ghi trùng lặp. Một tên xuất hiện nhiều lần ở các vị trí khác nhau thì gán từng lần.

### 3.2. Sự kiện

```json
{"event_type":"business_deal","participants":["FPT","NEC"],"evidence":["FPT ký hợp đồng với NEC."]}
```

Giữ nguyên cấu trúc đóng của schema v0.4: không thêm argument, trigger hoặc event_id vào đối tượng này. Mỗi event có ít nhất một đoạn evidence. Metadata (annotator, nguồn nhãn, phiên bản, hash, cờ rà soát, thời điểm) lưu riêng, không phải đích dự đoán.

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

### 5.6. Evidence

Mỗi event phải có ít nhất một đoạn nguyên văn từ `title` hoặc `clean_content`. Chọn câu/mệnh đề ngắn nhưng đủ xác định hành động và participant. Khi thông tin nằm ở nhiều câu, bổ sung những đoạn cần thiết, kể cả câu xác định chủ thể ở trước. Không ghép các mảnh rời thành một chuỗi không tồn tại trong bài, không viết tóm tắt, không thêm dấu ba chấm do người gán tạo. Tránh lấy cả bài khi vài câu đã đủ.

Trong giao diện, nên lưu vị trí field/start/end của từng đoạn evidence ở metadata hỗ trợ để phân biệt chuỗi xuất hiện lặp lại; khi xuất JSON gốc chỉ giữ danh sách chuỗi như v0.4. Evidence phục vụ nhận diện sự kiện trước; không thay đổi evidence Gold chỉ để làm tăng điểm argument của mô hình.

## 6. Argument Extraction — Phần mở rộng độc lập (chỉ hai loại)

### 6.1. Nguyên tắc chung

Argument là thông tin chi tiết gắn với một sự kiện cụ thể, phục vụ phân biệt và ghép các bản tin về cùng sự kiện. Bước này nhận **event type và evidence của một event đã có**; không tìm thêm event, không đổi loại, không sửa participant trong bản ghi gốc. Các loại `legal_regulatory`, `product_operations`, `corporate_change`, `other` không thuộc phạm vi argument. Không sinh bản ghi argument rỗng cho bốn loại này.

Chỉ trích xuất thông tin được evidence hỗ trợ. Nếu một thông tin có trong bài nhưng nằm ngoài evidence đầu vào, đánh dấu `ARG_OUTSIDE_EVIDENCE` ở metadata để phân tích mức độ đầy đủ của evidence; không đưa nó vào target argument theo giao thức evidence-only đang đề xuất. Nếu sau pilot quyết định cho phép thêm ngữ cảnh bài báo, phải freeze lại giao thức và áp dụng giống nhau cho cả người và mô hình.

Mọi trường thiếu thông tin để `null`; danh sách có nhiều phần tử dùng mảng, nếu không có thông tin cho cả trường thì `null`. Không dùng chuỗi `"unknown"`, `"N/A"`, số 0 hoặc một giá trị tự suy diễn để thay `null`. Không nhầm không áp dụng (ngoài hai loại) với thiếu thông tin (event thuộc hai loại).

Ưu tiên chuỗi nguyên văn, kèm span hỗ trợ cho từng giá trị khi công cụ cho phép. Argument là thông tin theo từng sự kiện, có thể chồng span với NER; quy tắc cấm chồng span chỉ áp dụng giữa các thực thể NER trong cùng trường. Một số argument như ngày, sản phẩm, kỳ báo cáo, tỷ lệ phần trăm không thuộc bốn nhãn NER nhưng vẫn được gán ở phần argument. Không thêm nhãn NER mới.

### 6.2. Earnings — Kết quả tài chính

| Trường đề xuất | Quy tắc |
|---|---|
| `company` | Công ty báo cáo/chủ thể của kết quả được nêu rõ. Không dùng công ty kiểm toán, nguồn dữ liệu hoặc doanh nghiệp so sánh thay cho chủ thể. |
| `reporting_period` | Kỳ báo cáo chính được nói rõ, giữ nguyên cách viết (quý III/2026, 9 tháng đầu năm, năm 2026). Không suy ra kỳ từ ngày đăng. |
| `metrics` | Danh sách các cặp chỉ tiêu – giá trị, có trường `period` nếu từng chỉ tiêu có kỳ riêng. Một event có thể có nhiều cặp. |
| `metrics[].metric` | Tên chỉ tiêu nguyên văn đủ phân biệt: doanh thu, lợi nhuận sau thuế, tăng trưởng doanh thu, kế hoạch lợi nhuận, EPS, NIM, NPL... |
| `metrics[].value` | Biểu thức giá trị gắn với đúng chỉ tiêu, bao gồm đơn vị hoặc dấu phần trăm được nêu; giữ từ chỉ ước lượng/so sánh nếu làm thay đổi ý nghĩa (khác ranh giới MONEY). Không tự tính. |
| `metrics[].period` | Kỳ riêng của cặp chỉ tiêu nếu nêu rõ; nếu không có thì `null`. Kỳ chung của event nằm ở `reporting_period`, không cần tự lặp lại. |

Quy tắc ghép chỉ tiêu – giá trị: không ghép doanh thu với số lợi nhuận; không trộn giá trị hiện tại với mức tăng trưởng; không nhập kế hoạch thành kết quả đã đạt. Có thể gán số tuyệt đối và mức tăng trưởng thành các cặp riêng khi bài nêu rõ. Số kỳ trước chỉ để so sánh không phải cặp kết quả chính, trừ khi chính kỳ đó là nội dung báo cáo độc lập. Khi có cả quý và lũy kế, giữ một event, dùng các kỳ riêng của từng cặp. Nếu kỳ chính không rõ hoặc có nhiều kỳ ngang nhau, `reporting_period: null`, ghi kỳ cho từng cặp.

Nếu chỉ biết tên chỉ tiêu nhưng không có giá trị, có thể ghi `value: null`; không tạo cặp từ con số không liên kết được với một chỉ tiêu. Phần trăm vẫn hợp lệ cho argument dù không phải MONEY. Không chuyển đổi đơn vị hay tính giá trị tăng/giảm chưa xuất hiện trong bài. 

**Ví dụ:** Evidence: “Alpha công bố kết quả quý III/2026: doanh thu 1.200 tỷ đồng, lợi nhuận sau thuế 150 tỷ đồng, tăng 20% so với cùng kỳ.”

```json
{
  "company": "Alpha",
  "reporting_period": "quý III/2026",
  "metrics": [
    {"metric": "doanh thu", "value": "1.200 tỷ đồng", "period": null},
    {"metric": "lợi nhuận sau thuế", "value": "150 tỷ đồng", "period": null},
    {"metric": "lợi nhuận sau thuế", "value": "tăng 20%", "period": null}
  ]
}
```

Ở ví dụ này `tăng 20%` được gắn với lợi nhuận theo ngữ cảnh liền kề. Nếu văn bản không làm rõ chỉ tiêu nào tăng, không đoán; đặt cờ rà soát. Hai giá trị tiền là MONEY, còn `20%` không phải MONEY.

**Ví dụ nhiều kỳ:** “Alpha báo cáo doanh thu quý III đạt 100 tỷ đồng, lũy kế 9 tháng đạt 280 tỷ đồng.” → một event; kỳ chung `null`; hai cặp doanh thu với `period` lần lượt `quý III`, `9 tháng`, không tự suy ra năm. Tên chỉ tiêu được dùng lại cho cặp lũy kế khi phép lược trong câu rõ ràng.

### 6.3. Business deal — Giao dịch/hợp tác

| Trường đề xuất | Quy tắc |
|---|---|
| `parties` | Danh sách các bên trực tiếp giao dịch. Có thể gồm tổ chức hoặc cá nhân được nêu rõ, kể cả khi không thuộc COMPANY; đây là argument, không thay đổi participant gốc. |
| `parties[].name` | Tên hoặc cách gọi cụ thể nguyên văn; không tự định danh bên vô danh. |
| `parties[].role` | Một trong `actor`, `counterparty`, `affected`, `other`, hoặc `null` nếu chưa đủ căn cứ. |
| `deal_object` | Đối tượng giao dịch, mục đích, tài sản/dịch vụ cụ thể được nêu. Lấy cụm nguyên văn ngắn đủ nghĩa; không tóm tắt suy diễn. |
| `deal_value` | Tổng giá trị giao dịch hoặc khoản tiền được mô tả rõ là giá trị giao dịch. Giữ biểu thức nguyên văn, bao gồm từ chỉ xấp xỉ nếu có. |
| `time_expression` | Cụm thời gian nguyên văn trực tiếp gắn với hành động giao dịch đang gán. |
| `event_date` | Ngày chính xác dạng ISO `YYYY-MM-DD` nếu có đủ căn cứ; không có thì `null`. |

Vai trò dùng enum kế thừa v0.3. Các định nghĩa vận hành dưới đây được đề xuất để pilot thống nhất cách áp dụng:

| Role | Cách sử dụng |
|---|---|
| `actor` | Bên thực hiện hành động trung tâm được nêu (bên mua/đầu tư/ký hoặc phát hành, tùy câu). |
| `counterparty` | Bên đối tác của hành động trung tâm, được xác định rõ (bên bán/nhận đầu tư/đối tác ký). |
| `affected` | Bên được nêu là đối tượng chịu tác động trực tiếp của giao dịch, không chỉ là doanh nghiệp có liên quan chung. Không biểu thị tác động tốt/xấu. |
| `other` | Bên thực sự có vai trò khác được nêu rõ nhưng không thuộc ba loại trên. |
| `null` | Không đủ căn cứ phân biệt vai trò. Không dùng `other` thay cho không biết. |

Trong câu đối xứng như “Alpha và Beta cùng ký thỏa thuận”, nếu không xác định được bên nào là actor và bên nào là counterparty, để role của cả hai là `null` theo quy ước pilot; không gán theo thứ tự tên. Nếu bài nói “Alpha mua cổ phần của Beta từ Gamma”, có thể phân biệt Alpha là actor, Gamma là counterparty, Beta là affected khi evidence xác nhận Beta là đối tượng trực tiếp của giao dịch. Không tự gán vai trò bên mua/bán ngoài evidence. Không tạo thêm taxonomy vai trò ngành.

**Giá trị và ngày:** không dùng vốn điều lệ, doanh thu, giá trị tài sản, giá cổ phiếu hoặc khoản tiền của giao dịch khác làm deal_value. Nếu có nhiều con số mà không xác định được tổng giá trị hoặc giá trị chính, để `null` và đặt cờ. Không tự cộng các khoản tiền. Ngày ký, ngày công bố, ngày dự kiến hoàn tất là các mốc khác nhau; lấy ngày của hành động đang được gán, không mặc định ngày đăng bài là ngày giao dịch. Có thể chuẩn hóa ngày tương đối (hôm qua...) nếu metadata ngày đăng chính xác và mối quan hệ thời gian không mơ hồ. Chỉ có tháng/năm/quý thì giữ `time_expression`, `event_date: null`. Không tự tạo ngày đầu/cuối tháng.

**Ví dụ:** Evidence: “Ngày 25/12/2026, Alpha ký hợp đồng với Beta cung cấp hệ thống lưu trữ trị giá 100 tỷ đồng.”

```json
{
  "parties": [
    {"name": "Alpha", "role": "actor"},
    {"name": "Beta", "role": "counterparty"}
  ],
  "deal_object": "hệ thống lưu trữ",
  "deal_value": "100 tỷ đồng",
  "time_expression": "Ngày 25/12/2026",
  "event_date": "2026-12-25"
}
```

Ví dụ thiếu thông tin: “Alpha và Beta công bố thỏa thuận hợp tác.” → parties gồm Alpha và Beta, role đều `null`, deal_object/deal_value/time_expression/event_date đều `null` nếu không có chi tiết khác trong evidence. Không dùng “hợp tác” như một đối tượng cụ thể khi bài không nêu đối tượng.

Ví dụ giao dịch cá nhân: “Ông An mua 100.000 cổ phiếu Alpha từ bà Bình.” Nếu sự kiện cụ thể và có ý nghĩa, có thể là business_deal, participants gốc rỗng khi Alpha không trực tiếp giao dịch; arguments có ông An và bà Bình với tên được nêu, vai trò tương ứng; `100.000 cổ phiếu Alpha` là đối tượng, không phải giá trị tiền.

### 6.4. Định dạng lưu trữ riêng cho argument (đề xuất kỹ thuật)

File core JSONL vẫn dùng schema v0.4. File argument JSONL riêng có một dòng cho mỗi event trong hai loại đủ phạm vi, kể cả khi mọi trường argument là `null`.

```json
{
  "article_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "event_index": 0,
  "event_type": "business_deal",
  "arguments": {
    "parties": [{"name":"Alpha","role":"actor"},{"name":"Beta","role":"counterparty"}],
    "deal_object": "hệ thống lưu trữ",
    "deal_value": "100 tỷ đồng",
    "time_expression": "Ngày 25/12/2026",
    "event_date": "2026-12-25"
  }
}
```

`event_index` là chỉ số từ 0 của event trong đúng bản core đã lưu, không phải khóa dùng để ghép event giữa hai annotator. Manifest của argument phải ghi hash bộ core và phiên bản article; nếu core thay đổi thứ tự hoặc nội dung, phải tạo phiên bản liên kết mới, không tái sử dụng index một cách âm thầm. Khi so sánh hai người hoặc model với Gold, ghép các sự kiện trước rồi mới so argument. Công cụ có thể lưu offset nguồn cho từng argument ở metadata hỗ trợ (bắt buộc đối với protocol strict span nếu được chọn); cần chốt schema sidecar/validator trước khi gán hàng loạt. Không sửa schema v0.4 hoặc evaluator V1 để chứa trường này.

## 7. Ví dụ tổng hợp và ca dễ bất đồng

| Văn bản minh họa | Kết quả theo guideline |
|---|---|
| Alpha công bố doanh thu quý III tăng 20%, lợi nhuận đạt 150 tỷ đồng. | Một earnings. Không tách doanh thu/lợi nhuận; MONEY là 150 tỷ đồng. Argument chứa các cặp chỉ tiêu–giá trị. |
| Alpha mong muốn đạt doanh thu 1.000 tỷ đồng vào 2030. | NER vẫn gán Alpha và số tiền; không event nếu chỉ là mong muốn. |
| ĐHĐCĐ Alpha thông qua kế hoạch lợi nhuận 1.000 tỷ đồng năm 2027. | Một earnings do kế hoạch đã được thông qua. |
| Alpha ký hai hợp đồng riêng với Beta và Gamma. | Hai deal nếu bài xác nhận hai giao dịch phân biệt; nếu là một thỏa thuận ba bên thì một deal. |
| Alpha tiếp tục là đối tác phân phối của Beta. | Không deal nếu không có diễn biến mới. |
| Alpha gia hạn hợp đồng với Beta. | Một business_deal. |
| Cơ quan quản lý phê duyệt thương vụ mua lại Beta của Alpha. | Một legal_regulatory; không tự thêm deal/hoàn tất nếu bài chỉ nêu phê duyệt. |
| Alpha hoàn tất mua lại Beta, nắm quyền kiểm soát. | Một corporate_change, không gán argument trong phạm vi pilot. |
| Alpha triển khai chương trình giảm lãi suất cho khách hàng. | Một product_operations nếu chương trình cụ thể. |
| Fed chính thức tăng lãi suất; NHNN bơm thanh khoản trên thị trường mở. | Hai event độc lập: legal_regulatory và other; không COMPANY cho hai ngân hàng trung ương. |
| GDP ở mức X, xuất khẩu đạt Y (chỉ mô tả tình trạng). | Không event độc lập chỉ vì có số liệu. |
| Chỉ số VN-Index tăng mạnh trong phiên hôm nay, là nội dung chính của bài. | Một other; VN-Index không phải COMPANY; participant có thể rỗng. |
| Theo Công ty Gamma, Alpha đã ký hợp đồng với Beta. | Gamma có thể là COMPANY nhưng không phải participant của deal; Alpha/Beta là các bên trực tiếp. |
| Alpha được trao giải doanh nghiệp xuất sắc. | Một other nếu là giải thưởng cho công ty. |
| Chủ tịch Alpha nhận giải thưởng cá nhân. | Không tự gán event doanh nghiệp. |
| Bài báo bị cắt giữa câu và không xác định đủ sự kiện. | Gán những gì có căn cứ, đặt cờ chất lượng; không coi như bài zero-event đáng tin cậy. |

## 8. Quy trình gán nhãn độc lập và bảo toàn dữ liệu

### 8.1. Trước khi gán

- Bảo toàn nhãn Claude gốc (nếu còn), nhãn đã được người rà soát, dataset/split V1, guideline và artifact đã freeze. Không ghi đè. Kiểm kê và ghi hash trước khi làm.
- Chuẩn bị 10–15 bài pilot ngoài tập đánh giá chính để hai người thử phần core. Hai người chỉ nhận văn bản gốc, metadata cần thiết, guideline và giao diện rỗng; không xem nhãn cũ, prediction hoặc nhãn của nhau. Không dùng AI gợi ý nhãn trong phiên gán độc lập.
- Chuẩn bị pilot argument 50–100 bài có earnings/business_deal (có thể bắt đầu 50 bài). Lấy từ phần phát triển ngoài Test; kiểm soát leakage group. Nếu hạn chế thời gian, làm business_deal trước. Cần có cả trường hợp thông tin đầy đủ và thiếu, nhiều sự kiện, nhiều chỉ tiêu, vai trò mơ hồ.
- Đo agreement trên pilot, rà lại bất đồng, làm rõ các quy tắc và chốt schema/validator. Chỉ freeze sau khi hai thành viên đồng ý. Không mặc định một ngưỡng agreement nào là yêu cầu của thầy. Nếu sửa quy tắc, tạo phiên bản mới và gán thử trên mẫu khác để kiểm chứng, không tính kết quả đã thảo luận là agreement độc lập.

### 8.2. Gán chính thức

- Lấy ngẫu nhiên khoảng 150–200 bài trong corpus để audit nhãn hiện tại theo yêu cầu của giảng viên. Chốt seed lấy mẫu, danh sách ID, phương pháp chọn theo leakage group; không chọn theo điểm model. Cả hai gán cùng danh sách bài, không chia đôi bài.
- Giữ riêng bộ nhãn A và B, manifest của từng người, thời gian, phiên bản guideline và cờ rà soát. Người gán từng xem bài/nhãn cũ phải ghi nhận giới hạn khả năng làm mù hoàn toàn; không cố nhớ hoặc tra lại nhãn.
- Không trao đổi đáp án trong khi gán chính thức. Nếu phát sinh vướng mắc, ghi câu hỏi riêng; chỉ thay guideline theo quy trình kiểm soát phiên bản, không đổi âm thầm giữa hai người.
- Chốt kế hoạch Test trước khi huấn luyện: nếu chọn từ corpus cũ, loại toàn bộ nhóm sự kiện Test khỏi Train/Dev của V2 và không dùng checkpoint từng học các bài/nhóm đó. Các bài cùng sự kiện phải nằm trong cùng tập. Tập gán lại từ corpus cũ có nhãn Gold mới nhưng không hoàn toàn mới với nghiên cứu V1; nếu cần kiểm chứng BX02 thật sự trên dữ liệu chưa từng dùng, ưu tiên một tập bài mới không trùng sự kiện với V1.
- Nếu mở rộng đánh giá argument ngoài pilot, bổ sung annotation argument độc lập trên một tập giữ riêng sau khi freeze argument guideline. Pilot dùng để chỉnh quy tắc không được coi là held-out test của argument.

### 8.3. Metadata và cờ rà soát

Manifest riêng lưu `article_id`, phiên bản bài, hash văn bản, ID annotator, nguồn nhãn (human independent / AI prelabel / human reviewed / adjudicated), phiên bản và hash guideline, thời gian, trạng thái hoàn thành, ghi chú và cờ. Với AI lưu thêm model/version và prompt hash thật. Không khai metadata do AI tự bịa.

Cờ đề xuất: `SOURCE_TRUNCATED`, `SOURCE_GARBLED`, `SOURCE_PLACEHOLDER`, `ENTITY_AMBIGUOUS`, `SPAN_AMBIGUOUS`, `EVENT_CENTRALITY_AMBIGUOUS`, `EVENT_SPLIT_MERGE`, `PARTICIPANT_AMBIGUOUS`, `EVIDENCE_AMBIGUOUS`, `ARG_ROLE_AMBIGUOUS`, `ARG_VALUE_AMBIGUOUS`, `ARG_DATE_AMBIGUOUS`, `ARG_OUTSIDE_EVIDENCE`. Đây là ghi chú, không phải nhãn đích. Các bài bị lỗi nguồn hoặc bất đồng chưa xử lý không mặc nhiên là Gold đủ tin cậy; ghi rõ bài bị loại và lý do.

## 9. Độ đồng thuận, thống nhất nhãn và đánh giá chất lượng

### 9.1. Độ đồng thuận trước khi thống nhất (IAA)

Lưu cả hai bộ nhãn gốc và tính chỉ số bằng code trước khi hai người xem kết quả nhau. F1 dùng `2 × số mục khớp / (số mục của A + số mục của B)`, với quy tắc ghép đã chốt. Báo số lượng mẫu, số khớp, không khớp, micro F1 và F1 từng nhóm. Với P/R có thể chọn A làm reference và B làm prediction để diễn giải, không coi A là chân lý; F1 ghép một-một theo tiêu chí đối xứng không phụ thuộc hướng so sánh. Trường hợp mẫu số bằng 0 báo N/A theo quy ước đã chốt, không tự cho F1 = 100%.

| Thành phần | Chỉ số và cách đo |
|---|---|
| NER | Strict Entity F1: trùng article, field, start, end, label. Báo F1 từng nhãn. Không cần mở rộng Experiment A để đo IAA. |
| Event Detection | F1 sau ghép sự kiện một-một theo evidence, chưa yêu cầu trùng event type. |
| Event Type | Typed Event F1 theo eval-v3 với điều kiện evidence đạt ngưỡng và cùng loại; báo từng event type. Có thể báo type accuracy trên cặp detection đã match để chẩn đoán riêng. |
| Participant | F1 trên các event đã ghép và F1 end-to-end; báo quy tắc đối chiếu chuỗi theo evaluator hiện tại. |
| Evidence | Exact match/overlap trên cặp event đã ghép; ghi rõ độ đo và mẫu số. Không đồng nhất overlap dùng để ghép event với token F1 của evidence. |
| Argument | Trên pilot, so sánh argument của event tương ứng theo từng trường; vai trò gắn với đúng bên, giá trị gắn đúng chỉ tiêu/kỳ. Báo F1 từng trường và micro F1, không tính `null`–`null` là TP. |

Đối với core, tái sử dụng evaluator `eval-v3` hiện tại để bảo toàn định nghĩa, ngưỡng và matching; Claude cần kiểm tra hàm ghép có phù hợp với IAA đối xứng không và khóa cấu hình trước khi chấm. Nếu cần phép ghép đối xứng cho IAA khác với evaluator chính thức, phải báo riêng, không sửa kết quả V1. Các ví dụ trong guideline không phải kết quả đo thật.

Đối với pilot argument, nên đo thêm agreement có điều kiện trên cùng một danh sách event và evidence đã được thống nhất từ dữ liệu phát triển, trong một lượt gán argument độc lập riêng, để tách bất đồng argument khỏi bất đồng phát hiện event. Không dùng lượt đó thay cho IAA core ban đầu. Đề xuất chấm strict theo span/chuỗi nguyên văn trên từng trường, bổ sung normalized match nếu cần cho số tiền/ngày. Freeze quy tắc chuẩn hóa trước khi đo. `event_date` so theo ngày ISO; time_expression so chuỗi; party-role so theo cặp (name, role), báo party identification riêng; earnings metric-value-period ghép một-một như một tuple để không chấm đúng số tiền gắn sai chỉ tiêu. Null–null không tạo TP; có giá trị ở một phía mà phía còn lại null là không khớp. Có thể báo tỷ lệ phát hiện trường vắng riêng. Không tự động coi giá trị khác nhau là đồng nghĩa khi chưa có quy tắc chuẩn hóa đã chốt. Báo kết quả trên event đã ghép và end-to-end; event thiếu sẽ làm mất các argument Gold tương ứng, event thừa sinh argument sai. Bốn loại ngoài phạm vi không đưa vào mẫu số argument.

### 9.2. Adjudication — Thống nhất nhãn

Sau khi đo IAA và lưu snapshot, hai người cùng đọc từng bất đồng: thiếu/thừa span, sai ranh giới, sai nhãn, thiếu/thừa event, split/merge, sai loại, participant, evidence hoặc argument. Thống nhất dựa trên guideline và văn bản, ghi lựa chọn của từng người, quyết định cuối và lý do. Trường hợp không thống nhất thì đánh dấu unresolved, xin giảng viên hỗ trợ nếu cần; không tự coi một người luôn đúng. Xuất Gold riêng, không sửa nhãn A/B gốc. Nộp được cả file nhãn độc lập và nhật ký adjudication.

### 9.3. Audit nhãn AI và nhãn đã rà soát

| So sánh | Mục đích |
|---|---|
| A vs B | IAA trước adjudication |
| Claude Original vs Gold | Chất lượng nhãn tự động lịch sử trên đúng mẫu đã chọn, nếu còn bản gốc |
| Human Reviewed vs Gold | Chất lượng bộ nhãn đã được nhóm rà soát trước đây |
| Claude Original vs Human Reviewed | Tỷ lệ chỉnh sửa lịch sử |
| Claude v0.5 vs Gold | Đánh giá gán nhãn tự động mới (chỉ khi cần), tách khỏi phép đo lịch sử |

Chỉ so sánh các trường tương thích giữa phiên bản; không phạt bản cũ vì không có argument vốn chưa thuộc schema. Nếu quy tắc core thay đổi thực chất sau pilot, phân biệt lỗi nhãn với thay đổi guideline, báo phạm vi tương thích. Tỷ lệ sửa/xóa tính trên số mục ban đầu, số thêm báo riêng; tách thay đổi span, label, event type, participant, evidence, không đếm trùng cùng mục khi tính tổng. Có thể báo tỷ lệ bài có ít nhất một thay đổi. Không còn Claude Original thì ghi không xác minh được tỷ lệ chỉnh sửa lịch sử; lần gán lại không phải bản gốc.

Kết quả trên mẫu ngẫu nhiên 150–200 bài chỉ ước lượng chất lượng quy trình nhãn của phần còn lại, không xác định chính xác lỗi từng bài Train. Pilot argument được chọn theo loại sự kiện nên không đại diện tỷ lệ tự nhiên của toàn corpus.

### 9.4. Khi nào mới cho Claude gán lại?

Sau khi freeze guideline, có thể chạy Claude trên một mẫu kiểm tra mù, không cung cấp Gold hoặc nhãn A/B; prompt/model/version được cố định. So sánh với Gold chỉ sau khi xuất prediction. Nếu dùng Gold để cải tiến prompt, mẫu đó trở thành dữ liệu phát triển, cần tập giữ riêng khác để đánh giá cuối. Dựa trên lỗi quan sát được để quyết định giữ, sửa có trọng điểm hoặc gán lại phần Train/Dev. Không mặc định gán lại toàn bộ 1.150 bài. Argument nếu mở rộng chỉ gán cho hai loại đã chọn. Không làm giàu dữ liệu hoặc đưa nhãn Gold vào Train/Dev.

## 10. Checklist trước khi hoàn thành một bài

- [ ] Đọc đủ tiêu đề và nội dung; không thay đổi văn bản nguồn.
- [ ] Gán đủ mọi lần xuất hiện của bốn nhãn NER, offset đúng, không chồng lấn.
- [ ] Đã xem xét cả sự kiện chính và phụ; không bỏ qua vì thiếu participant.
- [ ] Không gán số liệu nền, dự báo hoặc quan hệ cũ thành sự kiện nếu không có diễn biến.
- [ ] Mỗi event có đúng một loại, không trùng hoặc tách/gộp sai.
- [ ] Participant là COMPANY trực tiếp liên quan, khớp tên nguyên văn.
- [ ] Evidence nguyên văn, đủ hỗ trợ, không tự tạo thông tin.
- [ ] Nếu gán argument: chỉ hai loại, đúng sự kiện, đúng cặp chỉ tiêu–giá trị hoặc bên–vai trò, trường thiếu là null.
- [ ] Không xem nhãn Claude, prediction hoặc nhãn người còn lại trong phiên độc lập.
- [ ] Lưu ghi chú nếu không chắc; validator cấu trúc đạt không có nghĩa nhãn đã đúng ngữ nghĩa.

## 11. Đầu ra và quản lý phiên bản

Lưu riêng raw annotations, văn bản, manifest và adjudication log ở local hoặc kho nội bộ được phép truy cập. Không công khai trích đoạn bài báo hoặc nhãn có nội dung bản quyền hạn chế. Notebook, metrics tổng hợp, CSV đã loại nội dung bài báo và hình minh họa tổng hợp có thể đưa vào repo theo quy định hiện có.

Các tệp cần có: `annotator_a.jsonl`, `annotator_b.jsonl`, manifest của mỗi người, `agreement_metrics.json`, bảng bất đồng, `adjudication_log.jsonl`, `gold_core.jsonl`, và các bản ghi argument tương ứng riêng nếu thực hiện. Tên/đường dẫn thực tế do nhóm chốt sau audit repo.

Trước khi freeze v0.5: kiểm tra bản hướng dẫn này với code validator hiện có; chốt các đề xuất mới về role mơ hồ, cặp chỉ tiêu–giá trị, null, evidence-only và matching/normalization; hoàn thành pilot; tạo bản ghi version/hash của guideline, schema, prompt (nếu dùng AI), validator và evaluator/protocol. Duy trì một tài liệu guideline đang có hiệu lực cho vòng mới. Giữ nguyên các guideline v0.2/v0.3/v0.4, phụ lục, prompt, schema và manifest cũ phục vụ tái lập; không xóa hoặc sửa file đã freeze. Có thể cập nhật README/index để trỏ tới v0.5 khi được duyệt.

## 12. Nguồn đối chiếu và các quyết định mới cần duyệt

Tài liệu nguồn đã đọc từ nhánh `main` của repository `HuyyGiaa/business-event-intelligence`:

- [ANNOTATION_GUIDELINES_v0.4.md](https://github.com/HuyyGiaa/business-event-intelligence/blob/main/experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.4.md) — quy tắc core; Git blob `feb9ae8b0a3f677c37c7dc62bc44669d53e045e3`.
- [ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md](https://github.com/HuyyGiaa/business-event-intelligence/blob/main/experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md) — ưu tiên hơn quy tắc cũ khi mâu thuẫn; Git blob `e28c5f1fb2c77bb1955bbc7c4d8fac7546276a49`.
- [EFFECTIVE_v0.4-rev1+add1.json](https://github.com/HuyyGiaa/business-event-intelligence/blob/main/experiments/annotation/guidelines/EFFECTIVE_v0.4-rev1%2Badd1.json) — xác định thành phần có hiệu lực và hash lịch sử; Git blob `a8df4b39eabcce0e6574dfb24e0aa91194a3f9f8`.
- [ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md](https://github.com/HuyyGiaa/business-event-intelligence/blob/main/experiments/annotation/guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md), §3.3 — enum vai trò và quy tắc ngày; Git blob `096c46c29d382946d6ba3d7b4a1ff0f2ac7800d3`.
- [article_annotation_v0.4.schema.json](https://github.com/HuyyGiaa/business-event-intelligence/blob/main/experiments/annotation/schemas/article_annotation_v0.4.schema.json) — cấu trúc core hiện hành; Git blob `019e1f1397c3a9e06cf177d6c3e56fb1728971ba`.
- Góp ý của giảng viên ngày 28/12/2026 và phản hồi ngày 30/12/2026 do nhóm cung cấp: gán nhãn độc lập, giữ trigger-free, thêm argument ít và theo hai loại, đánh giá riêng và ưu tiên dữ liệu trước.

Các quyết định mới chưa freeze: dùng sidecar argument liên kết bằng event_index và hash core; cho phép bên phi doanh nghiệp trong argument nhưng không trong participant; role null khi đối xứng hoặc không rõ; kỳ riêng cho mỗi chỉ tiêu; biểu thức thời gian gốc kèm ngày ISO; evidence-only làm đầu vào; protocol chấm argument và pilot như mục 8–9. Đây là thiết kế đề xuất phù hợp yêu cầu thầy, không phải quy định đã có trong schema v0.4. Chưa xác minh code local hoặc các file annotation lịch sử, chưa triển khai validator/schema sidecar, chưa tạo split, chưa gán nhãn mới và chưa thay đổi repository.
