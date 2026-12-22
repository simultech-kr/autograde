"""Parse a spreadsheet paste locally, without reading or changing the draft form."""

SCRIPT = r"""
  const parseCaseTable = (raw, appendNewline) => {
    // Report spreadsheet rows, not physical lines inside a quoted cell.
    let row = 1;
    const fail = reason => { throw new Error(row + '행 · ' + reason); };
    if (typeof raw !== 'string') fail('표의 셀을 복사하여 붙여넣으세요.');
    if (raw.length > 65536 || new Blob([raw]).size > 65536) {
      fail('붙여넣은 표 전체가 64 KiB를 초과합니다. 표를 줄이거나 채점 ZIP을 사용하세요.');
    }
    const text = raw.replace(/^\uFEFF/, '').replace(/\r\n/g, '\n');
    if (!text.trim()) fail('제목, 입력, 예상 출력, 배점 열을 복사하여 붙여넣으세요.');
    const headers = [
      ['제목', '케이스 제목'], ['입력'], ['예상 출력'], ['배점'],
      ['평가 요소', '학생 공개 평가 요소'], ['힌트', '학생용 수정 가이드'],
    ];
    const tests = [];
    let width = 0;
    const readRow = fields => {
      if (fields.length < 4 || fields.length > 6) {
        fail('제목, 입력, 예상 출력, 배점 순서로 4~6열을 탭으로 구분하세요.');
      }
      if (row === 1) {
        width = fields.length;
        if (fields.every((field, i) => headers[i].includes(field))) return;
      }
      if (fields.length !== width) fail('첫 행과 같은 ' + width + '열로 맞추세요.');
      if (tests.length >= 50) fail('테스트는 최대 50개까지 추가할 수 있습니다.');
      const [label, input, expected, points, evaluation = '', hint = ''] = fields;
      const title = label.trim();
      if (!title || label.includes('\n') || [...label].length > 200) {
        fail('제목은 한 줄로 1~200자 이내로 입력하세요.');
      }
      const weight = points.trim();
      const score = Number(weight);
      if (!/^(?:\d+|\d*\.\d+)$/.test(weight) || !(score > 0 && score <= 10000)) {
        fail('배점은 0보다 크고 10,000 이하인 정수 또는 소수로 입력하세요.');
      }
      if ([...evaluation].length > 2048) fail('평가 요소는 2,048자 이하로 줄이세요.');
      if ([...hint].length > 2048) fail('힌트는 2,048자 이하로 줄이세요.');
      const output = appendNewline && expected && !expected.endsWith('\n') ? expected + '\n' : expected;
      tests.push({title, input, output, weight, evaluation, hint});
    };

    // A quoted cell can contain tabs, line breaks and doubled quotation marks.
    let fields = [], cell = '', quoted = false, closed = false;
    for (let i = 0; i <= text.length; i++) {
      const c = text[i];
      if (quoted) {
        if (c === undefined) fail('셀을 여는 큰따옴표와 닫는 큰따옴표를 확인하세요.');
        if (c !== '"') cell += c;
        else if (text[i + 1] === '"') { cell += '"'; i++; }
        else { quoted = false; closed = true; }
      } else if (c === '\t' || c === '\n' || c === undefined) {
        if (c === undefined && text.endsWith('\n')) break;
        if (/[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]/u.test(cell)) {
          fail('지원하지 않는 제어 문자 또는 손상된 문자를 제거하세요.');
        }
        fields.push(cell);
        cell = '';
        closed = false;
        if (c === '\t') {
          if (fields.length === 6) fail('최대 6열까지 지원합니다. 공개 여부는 편집기에서 선택하세요.');
        } else {
          readRow(fields);
          fields = [];
          row++;
        }
      } else if (closed) {
        fail('닫는 큰따옴표 다음에는 탭이나 줄바꿈만 사용할 수 있습니다.');
      } else if (c === '"') {
        if (cell) fail('큰따옴표가 있는 셀은 전체를 큰따옴표로 감싸고 안쪽 따옴표를 두 번 쓰세요.');
        quoted = true;
      } else {
        cell += c;
      }
    }
    if (!tests.length) fail('제목 행 아래에 테스트를 한 행 이상 입력하세요.');
    return tests;
  };
"""
