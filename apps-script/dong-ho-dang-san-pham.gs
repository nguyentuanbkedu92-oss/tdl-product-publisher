/**
 * Đồng hồ Apps Script cho hệ Đăng sản phẩm WordPress (hệ riêng).
 *
 * CÀI ĐẶT (làm 1 lần trong Apps Script gắn với Sheet Đăng sản phẩm):
 * 1. Thêm file này vào project Apps Script hiện có (giữ nguyên file/menu
 *    "Đăng sản phẩm > Đẩy ngay" cũ, không xóa chức năng cũ).
 * 2. Trong hàm onOpen() hiện có, thêm 3 dòng vào menu "Đăng sản phẩm":
 *      .addItem('Bật đồng hồ tự động 30 phút', 'batDongHoDangSanPham')
 *      .addItem('Tắt đồng hồ tự động', 'tatDongHoDangSanPham')
 *      .addItem('Xem trạng thái đồng hồ', 'xemTrangThaiDongHoDangSanPham')
 *    (Nếu project chưa có onOpen thì mới tạo onOpen chứa cả Đẩy ngay cũ
 *     lẫn 3 mục trên; tuyệt đối không tạo 2 hàm onOpen trùng nhau.)
 * 3. Chạy hàm batDongHoDangSanPham 1 lần và cấp quyền nếu Google hỏi.
 *    Hàm tự xóa trigger cũ của chính nó rồi tạo đúng 1 trigger 30 phút,
 *    nên bấm lại nhiều lần cũng không nhân đôi trigger.
 *
 * Token: dùng lại GITHUB_TOKEN đã có trong Script Properties (cùng token
 * menu Đẩy ngay đang dùng). Không dán token vào code/Sheet/chat.
 * Lịch GitHub (cron 22,52) giữ làm dự phòng; concurrency của workflow
 * chống 2 lượt chạy chồng nhau, mỗi lượt tối đa 6 sản phẩm.
 */

var DONG_HO_SP_HANDLER = 'dongHoDangSanPham';
var DONG_HO_SP_LAN_CUOI = 'DONG_HO_SP_LAN_CUOI_MS';
var DONG_HO_SP_REPO = 'nguyentuanbkedu92-oss/tdl-product-publisher';
var DONG_HO_SP_WORKFLOW = 'publish-products.yml';

/** Gọi workflow_dispatch trên GitHub. Trả về mã HTTP (204 = đã nhận). */
function dispatchDangSanPham_(limit, onlyRow) {
  var token = PropertiesService.getScriptProperties().getProperty('GITHUB_TOKEN');
  if (!token) {
    throw new Error('Chưa có GITHUB_TOKEN trong Script Properties. ' +
      'Vào Cài đặt dự án > Thuộc tính của tập lệnh để Tuấn tự dán token.');
  }
  var url = 'https://api.github.com/repos/' + DONG_HO_SP_REPO +
    '/actions/workflows/' + DONG_HO_SP_WORKFLOW + '/dispatches';
  var headers = {
    Authorization: 'Bearer ' + token,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28'
  };
  var res = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: headers,
    payload: JSON.stringify({
      ref: 'main',
      inputs: {
        limit: String(limit || 6),
        only_row: String(onlyRow || 0)
      }
    }),
    muteHttpExceptions: true
  });
  if (res.getResponseCode() === 422) {
    // Workflow bản cũ chưa khai báo inputs: gọi lại không inputs,
    // publisher tự dùng mặc định 6/lượt (run-now.txt vẫn giới hạn được).
    res = UrlFetchApp.fetch(url, {
      method: 'post',
      contentType: 'application/json',
      headers: headers,
      payload: JSON.stringify({ ref: 'main' }),
      muteHttpExceptions: true
    });
  }
  return res.getResponseCode();
}

/**
 * Hàm đồng hồ chạy mỗi 30 phút bởi trigger.
 * Chỉ gọi GitHub trong khung 5h-21h giờ Việt Nam; chống gọi trùng
 * nếu 2 trigger/lượt sát nhau dưới 25 phút.
 */
function dongHoDangSanPham() {
  var hour = Number(Utilities.formatDate(new Date(), 'Asia/Ho_Chi_Minh', 'H'));
  if (hour < 5 || hour >= 21) return;
  var props = PropertiesService.getScriptProperties();
  var last = Number(props.getProperty(DONG_HO_SP_LAN_CUOI) || 0);
  var nowMs = Date.now();
  if (last && nowMs - last < 25 * 60 * 1000) return;
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) return;
  try {
    var code = dispatchDangSanPham_(6, 0);
    if (code === 204) {
      props.setProperty(DONG_HO_SP_LAN_CUOI, String(nowMs));
    } else {
      console.error('Đồng hồ đăng sản phẩm: GitHub trả HTTP ' + code);
    }
  } finally {
    lock.releaseLock();
  }
}

/** Bật đồng hồ: đúng 1 trigger 30 phút cho dongHoDangSanPham. */
function batDongHoDangSanPham() {
  tatDongHoDangSanPham_(true);
  ScriptApp.newTrigger(DONG_HO_SP_HANDLER)
    .timeBased()
    .everyMinutes(30)
    .create();
  thongBaoDongHo_('Đã bật đồng hồ tự động đăng sản phẩm mỗi 30 phút ' +
    '(chỉ chạy 5h-21h giờ Việt Nam, tối đa 6 sản phẩm/lượt). ' +
    'Lịch GitHub vẫn giữ làm dự phòng.');
}

/** Tắt đồng hồ (menu Đẩy ngay và lịch dự phòng GitHub vẫn dùng được). */
function tatDongHoDangSanPham() {
  var n = tatDongHoDangSanPham_(true);
  thongBaoDongHo_('Đã tắt đồng hồ tự động đăng sản phẩm' +
    (n ? ' (' + n + ' trigger)' : '') +
    '. Menu Đẩy ngay vẫn bấm tay được, lịch dự phòng GitHub vẫn còn.');
}

function tatDongHoDangSanPham_(silent) {
  var triggers = ScriptApp.getProjectTriggers();
  var n = 0;
  for (var i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === DONG_HO_SP_HANDLER) {
      ScriptApp.deleteTrigger(triggers[i]);
      n++;
    }
  }
  return n;
}

/** Báo trạng thái rõ cho Tuấn ngay trong Sheet. */
function xemTrangThaiDongHoDangSanPham() {
  var triggers = ScriptApp.getProjectTriggers();
  var n = 0;
  for (var i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === DONG_HO_SP_HANDLER) n++;
  }
  var last = Number(PropertiesService.getScriptProperties()
    .getProperty(DONG_HO_SP_LAN_CUOI) || 0);
  var lastText = last
    ? Utilities.formatDate(new Date(last), 'Asia/Ho_Chi_Minh', 'dd/MM/yyyy HH:mm')
    : 'chưa có lượt đồng hồ nào';
  thongBaoDongHo_(
    'Đồng hồ đăng sản phẩm: ' + (n ? 'ĐANG BẬT (' + n + ' trigger, mỗi 30 phút, 5h-21h)' : 'ĐANG TẮT') +
    '\nLượt đồng hồ gọi GitHub gần nhất: ' + lastText +
    '\nDự phòng: lịch GitHub phút 22 và 52 mỗi giờ.');
}

function thongBaoDongHo_(msg) {
  try {
    SpreadsheetApp.getUi().alert(msg);
  } catch (e) {
    console.log(msg);
  }
}
