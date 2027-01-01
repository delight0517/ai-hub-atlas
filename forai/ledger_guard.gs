/*
 * For AI 시트의 '처리장부'를 지키는 Google Apps Script.
 * 장부에 구현 증거(PR·커밋·배포)와 함께 적힌 Task ID 의 열린 줄(todo·in_progress·blocked)은 상태를 done 으로 바꿉니다.
 * 실행기(PC·Codex·Claude)는 todo 만 가져가므로 끝난 일을 다시 잡지 않습니다.
 * 상태(C열)만 바꾸고, 지우거나 다른 칸을 고치지 않습니다. AI 호출이 없고 컴퓨터가 꺼져 있어도 돕니다.
 * 설치: forai/README.md
 */
var OPEN = { todo: true, in_progress: true, blocked: true };

function when_(v) {
  if (Object.prototype.toString.call(v) === '[object Date]') return v.getTime();
  var s = String(v || '').trim().replace(' ', 'T');
  if (!s) return NaN;
  if (!/(Z|[+-]\d\d:?\d\d)$/.test(s)) s += '+09:00'; // 시간대가 없으면 한국 시각
  return Date.parse(s);
}

// 문서·시안 링크만 있거나 넘길 일이 남았다고 적힌 기록은 '끝'이 아닙니다.
var DOC_ONLY = /docs\.google\.com|drive\.google\.com|\.(jpg|jpeg|png)\b/i;
var STILL_OPEN = /인계|대기|\[(HUMAN|DEVICE|APPROVAL|PC)/i;

function finished_(r) {
  var evidence = String(r[2] || '').trim();
  return !!evidence && !DOC_ONLY.test(evidence) && !STILL_OPEN.test(String(r[4] || ''));
}

/** tasks: Tasks 탭 A:F 행(머리글 제외), ledger: 처리장부 A:E 행. 닫을 시트 행 번호를 돌려줍니다. */
function rowsToClose(tasks, ledger) {
  var done = {};
  ledger.forEach(function (r) {
    var id = String(r[0] || '').trim();
    if (id && finished_(r)) done[id] = when_(r[3]);
  });
  var out = [];
  tasks.forEach(function (r, i) {
    var id = String(r[0] || '').trim();
    if (!Object.prototype.hasOwnProperty.call(done, id) || !OPEN[String(r[2]).trim()]) return;
    // 장부 기록 뒤에 줄을 다시 고쳤으면 다시 연 것으로 보고 둡니다.
    if (when_(r[5]) > done[id]) return;
    out.push(i + 2);
  });
  return out;
}

function guard() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    var book = SpreadsheetApp.getActive();
    var tasks = book.getSheetByName('Tasks');
    var ledger = book.getSheetByName('처리장부');
    if (tasks.getLastRow() < 2 || ledger.getLastRow() < 2) return;
    var rows = rowsToClose(
      tasks.getRange(2, 1, tasks.getLastRow() - 1, 6).getValues(),
      ledger.getRange(2, 1, ledger.getLastRow() - 1, 5).getValues());
    rows.forEach(function (row) { tasks.getRange(row, 3).setValue('done'); });
    if (rows.length) console.log('closed rows: ' + rows.join(', '));
  } finally {
    lock.releaseLock();
  }
}

/** 한 번만 실행: 5분마다 guard 를 돌립니다. */
function setupGuard() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'guard') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('guard').timeBased().everyMinutes(5).create();
  guard();
}
