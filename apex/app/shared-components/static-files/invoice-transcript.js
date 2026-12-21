window.InvoiceTranscript = class InvoiceTranscript {
  // Only interpret a hyphen at an actual line boundary. Keep literal separators
  // in non-breaking compounds, identifiers, ranges and URLs.
  static endsHyphen(text) {
    return /[\p{L}\p{M}\p{N}][-\u00ad\u2010\u2011]$/u.test(text);
  }

  static splitWord(left, right) {
    if (!this.endsHyphen(left) || !/^\p{L}/u.test(right)) return false;
    if (left.endsWith("\u00ad")) return true;
    if (left.endsWith("\u2011")) return false;
    const prefix = left.slice(0,-1).match(/\S+$/u)[0].replace(/^[("'“«]+/u,"");
    if (!/^[\p{L}\p{M}]+$/u.test(prefix) || /^\p{L}*(?:[\d_/@]|-[\p{L}\p{N}])/u.test(right)) return false;
    // An accented adjective often introduces a compound such as técnico-legal.
    if (/[áéíóú].*ic[oa]s?$/iu.test(prefix) && !/^mente\b/u.test(right)) return false;
    if (this.upper(prefix)) return prefix.length >= 4 && /^\p{Lu}{2}/u.test(right);
    return /^\p{Ll}/u.test(right);
  }

  static joinText(left, right) {
    if (this.endsHyphen(left) && /^[\p{L}\p{N}]/u.test(right)) {
      return (this.splitWord(left, right) ? left.slice(0,-1) : left) + right;
    }
    return left + " " + right;
  }

  static unwrap(text) {
    return text.replace(/[-\u00ad\u2010\u2011][ \t]*(?:\r\n?|\n)[ \t]*(?=[\p{L}\p{N}])/gu, (gap, index) => {
      const left = text.slice(0,index+1);
      if (!this.endsHyphen(left)) return gap;
      return this.splitWord(left, text.slice(index+gap.length)) ? "" : gap[0];
    });
  }

  // PDFium and OCR use the same normalized rectangle, measured from the top left.
  static positioned(line) {
    let box = line.EVIDENCE_BOX;
    try { if (typeof box === "string") box = JSON.parse(box); } catch { return null; }
    if (!Array.isArray(box) || box.length !== 4 || !box.every(n => Number.isFinite(n) && n >= 0 && n <= 1)) return null;
    const [left, top, right, bottom] = box;
    if (left >= right || top >= bottom) return null;
    const lines = this.unwrap(line.TEXT_VALUE).split(/\r\n?|\n/).filter(s => s.trim());
    return {left, top, right, bottom, lines:lines.map(s => s.trim()), indents:lines.map(s => this.indent(s))};
  }

  static rowEnd(rows, end, width) {
    let index = end+1;
    if (end >= 0 && rows[index][0].top-rows[end][0].top > .06) return null;
    if (rows[index].length === 1) index++;
    const main = rows[index];
    if (!main || main.length < width-1 || main[0].top-rows[end+1][0].top > .011) return null;
    if (rows[index+1]?.length === 1 && rows[index+1][0].top-main[0].top <= .011) index++;
    return index;
  }

  static headerKey(row) {
    return row.map(c => c.lines.join(" ").toLowerCase().replace(/\s+/g, " ").trim()).join("\n");
  }

  static isHeader(row) {
    return row.length >= 2 && row.every(c => c.lines.length === 1 &&
      /\p{L}/u.test(c.lines[0]) && !c.lines[0].includes(":") && c.lines[0].length <= 60);
  }

  static repeatsHeader(row, headers) {
    return this.headerKey(row) === this.headerKey(headers) &&
      row.every((cell,i) => Math.abs(cell.left-headers[i].left) < .025);
  }

  // A page can resume directly with data. Require matching positions and numeric
  // columns so a different text heading cannot be silently consumed as data.
  static resumesData(row, previous) {
    const last = previous.table.rows.at(-1);
    const numeric = s => /^[\p{Sc}\s+-]*\d[\d.,%\s-]*$/u.test(s);
    return row.length === last.length && previous.lastRow.length === row.length && last.some(numeric) &&
      row.every((cell,i) => numeric(cell.lines.join(" ")) === numeric(last[i]) &&
        Math.abs(cell.left-previous.lastRow[i].left) < .035);
  }

  static columnValues(parts, edges) {
    const values = Array.from({length:edges.length+1}, () => []);
    for (const part of parts) {
      const center = (part.left+part.right)/2;
      const col = edges.filter(edge => center >= edge).length;
      values[col].push(part.lines.join(" "));
    }
    return values.map(v => v.length ? v.reduce((left,right) => this.joinText(left,right)) : "");
  }

  static continuesText(left, right) {
    if (!/^\p{Ll}/u.test(right) || /[.!?:;…]$/.test(left)) return false;
    const code = s => /^\S*[\d_/-]\S*$/u.test(s);
    return /\p{L}/u.test(left) && !code(left) && !code(right);
  }

  // A split can finish a description or supply cells missing from the first half.
  // Never concatenate conflicting IDs, quantities or amounts.
  static joinCells(before, after) {
    if (!before[0] || !before.every((value,i) => value || after[i])) return null;
    if (after.every(Boolean) && before.every(Boolean)) return null;
    const result = before.slice();
    for (const [i,value] of after.entries()) {
      if (!value) continue;
      if (!before[i]) result[i] = value;
      else {
        if (!this.splitWord(before[i], value) && !this.continuesText(before[i], value)) return null;
        result[i] = this.joinText(before[i], value);
      }
    }
    return result;
  }

  // The final fragment may be too sparse for the regular row reader.
  static boundaryValues(rows, grid, edges) {
    if (grid.end === rows.length-1) return grid.rows.at(-1);
    if (grid.end < 0 || grid.end !== rows.length-2) return null;
    const last = rows.at(-1);
    if (last[0].top - rows[grid.end][0].top > .06) return null;
    return this.columnValues(last, edges);
  }

  static splitRow(rows, grid, headers, edges, next) {
    const last = rows.at(-1);
    if (!next?.length || last[0].bottom <= .80 || next[0][0].top >= .18) return;
    const repeated = this.repeatsHeader(next[0], headers);
    const head = next[repeated ? 1 : 0];
    if (!head || head[0].top >= .2 || this.section(head[0].lines[0])) return;
    const before = this.boundaryValues(rows, grid, edges);
    if (!before || !this.alignedParts(head, last, headers)) return;
    const merged = this.joinCells(before, this.columnValues(head, edges));
    if (!merged) return;
    if (grid.end === rows.length-1) grid.rows.pop();
    grid.rows.push(merged);
    grid.end = rows.length-1;
    grid.skip = repeated ? 2 : 1;
  }

  static alignedParts(parts, last, headers) {
    return parts.every(cell => [...last, ...headers].some(ref =>
      Math.abs(cell.left-ref.left) < .03 || Math.abs(cell.right-ref.right) < .03));
  }

  // Use the gaps between headings as column boundaries. A wrapped description
  // may start just above the row of numbers and finish just below it.
  static readColumns(rows, start, headers, next, repeated = false) {
    const edges = headers.slice(1).map((cell,k) => (headers[k].right+cell.left)/2);
    const records = [];
    let end = start;
    while (end+1 < rows.length) {
      const index = this.rowEnd(rows, end, headers.length);
      if (index === null) break;
      const parts = rows.slice(end+1,index+1).flat();
      const values = this.columnValues(parts, edges);
      // A distinct record may start the next page with a blank value.
      if (values.some(v => !v) && !(repeated && end === start && parts.length >= 2 &&
          this.alignedParts(parts, [], headers))) break;
      records.push(values);
      end = index;
    }
    const grid = {rows:records, end};
    this.splitRow(rows, grid, headers, edges, next);
    return grid;
  }

  static tableAt(rows, start, previous, pairs, next) {
    // The previous page already contributed these cells to its last logical row.
    if (start === 0 && previous?.skip) {
      const {headers, table, skip} = previous;
      const grid = this.readColumns(rows, skip-1, headers, next);
      table.rows.push(...grid.rows);
      return {table, headers, end:grid.end, skip:grid.skip, repeated:skip === 2};
    }
    const row = rows[start];
    const nearTop = previous?.table && start === 0 && row[0].top < .18;
    const repeated = nearTop && this.repeatsHeader(row, previous.headers);
    const direct = nearTop && !repeated && this.resumesData(row, previous);
    if (!direct && !this.isHeader(row)) return null;
    if (!direct && row.length === 2 && !pairs.has(this.headerKey(row))) return null;
    const headers = direct ? previous.headers : row;
    const grid = this.readColumns(rows, direct ? -1 : start, headers, next, repeated);
    if (!grid.rows.length) return null;
    const table = repeated || direct ? previous.table : {columns:headers.map(c => c.lines[0]), rows:[]};
    table.rows.push(...grid.rows);
    return {table, headers, end:grid.end, skip:grid.skip, repeated};
  }

  // Match short running matter only in the outer margins, never in the body.
  static marginKey(cell, page) {
    if (!cell || cell.bottom-cell.top > .04 || cell.lines.length > 2) return null;
    const side = cell.bottom <= .07 ? "top" : cell.top >= .93 ? "bottom" : null;
    if (!side) return null;
    let text = cell.lines.join(" ").replace(/\s+/g, " ").toLowerCase();
    // Normalize pagination without collapsing distinct contract numbers or dates.
    const number = text.match(/(?:^|(?:^|\s)(?:p[aá]g(?:ina)?\.?|page)\s*)(\d+)(?:\s*(?:de|of|\/)\s*\d+)?$/u);
    if (number && +number[1] === +page) text = text.slice(0, number.index) + " #";
    return side + ":" + text;
  }

  static upper(s) { return /\p{Lu}/u.test(s) && s === s.toUpperCase(); }
  static section(s) { return /^\d{1,2}[.)]\s+\p{L}/u.test(s) && s.length <= 110; }
  static label(s) { return s.length <= 74 && /^\p{L}/u.test(s) && (s.endsWith(":") || (this.upper(s) && !/\d/.test(s))); }
  static clause(s) { return this.upper(s) && /^\p{Lu}{4,}(?:\s+\p{Lu}+)?\.\s+\p{Lu}/u.test(s); }

  static field(blocks, name, value) {
    if (!blocks.at(-1)?.fields) blocks.push({fields:true, columns:["Field", "Value"], rows:[]});
    blocks.at(-1).rows.push([name.replace(/:$/, ""), value]);
  }

  static paragraph(blocks, text) {
    if (text) blocks.push({text});
  }

  static groupPages(lines) {
    const groups = new Map();
    for (const line of lines) {
      const page = line.PAGE_NO;
      if (!groups.has(page)) groups.set(page, []);
      if (!line.TEXT_VALUE?.trim()) {
        if (line.TEXT_TRUNCATED) groups.get(page).incomplete = true;
        continue;
      }
      const cell = this.positioned(line);
      groups.get(page).push({cell, key:this.marginKey(cell, page), line});
    }
    return groups;
  }

  // Keep aligned rows out of the margin filter, including repeated values.
  static protectTableRows(fragments) {
    const rows = this.alignedRows(fragments.map(f => f.cell).filter(Boolean));
    const protectedCells = new Set(), pairHeaders = [];
    for (const [i,row] of rows.entries()) {
      if (row.length < 2) continue;
      const nearby = other => other?.length === row.length && Math.abs(other[0].top-row[0].top) <= .06;
      const header = this.isHeader(row) && rows[i+1]?.[0].top-row[0].top <= .06;
      if (row.length === 2 && header) pairHeaders.push(this.headerKey(row));
      if (header || nearby(rows[i-1]) || nearby(rows[i+1])) row.forEach(cell => protectedCells.add(cell));
    }
    for (const f of fragments) {
      if (protectedCells.has(f.cell)) f.key = null;
    }
    return pairHeaders;
  }

  // Two-column headers must recur on another page to distinguish them from form fields.
  static pagePatterns(groups) {
    const firstPage = new Map(), repeated = new Set(), pairs = new Set();
    function record(key, page, matches) {
      if (!firstPage.has(key)) firstPage.set(key, page);
      else if (firstPage.get(key) !== page) matches.add(key);
    }
    for (const [page, fragments] of groups) {
      for (const key of this.protectTableRows(fragments)) record(key, page, pairs);
      for (const f of fragments) {
        if (f.key) record(f.key, page, repeated);
      }
    }
    return {repeated, pairs};
  }

  static pageLayout(fragments, repeated) {
    const kept = fragments.filter(f => !repeated.has(f.key));
    const cells = kept.map(f => f.cell);
    const text = kept.map(f => f.line.TEXT_VALUE);
    const count = text.reduce((sum,s) => sum + [...s].length, 0);
    const complete = !fragments.incomplete && !fragments.some(({line}) => line.FRAGMENT_TRUNCATED || line.TEXT_TRUNCATED);
    if (cells.some(cell => !cell)) return {count, complete, raw:this.unwrap(text.join("\n"))};
    return {count, complete, rows:this.layoutRows(cells)};
  }

  // The browser and Oracle PURE MLE consume exactly the same Markdown rows.
  static markdown(block) {
    const literal = s => s.replace(/([\\\x60*_[\]<>|~&#@]|:(?=\/\/))/g, "\\$1")
      .replace(/\bwww\./gi, s => s.slice(0,-1)+"\\.");
    const prose = text => literal(text).replace(/^([-+=]|\d+[.)])(?=\s|$)/, m => m.slice(0,-1)+"\\"+m.at(-1));
    const pipe = row => "| " + row.map(literal).join(" | ") + " |";
    if (block.columns) {
      const header = pipe(block.columns)+"\n"+pipe(block.columns.map(() => "---"));
      return {header, lines:block.rows.map(pipe)};
    }
    if (block.list) {
      const indents = [""];
      const lines = block.list.map(({depth, number, suffix, text}) => {
        const marker = number == null ? "-" : number+suffix;
        indents[depth+1] = indents[depth]+" ".repeat(Math.max(4,marker.length+1));
        return indents[depth]+marker+" "+prose(text);
      });
      return {lines};
    }
    if (block.raw != null) return {lines:[block.raw.replace(/\r\n?/g, "\n").replace(/^/gm, "    ")]};
    return {lines:[block.level ? "#".repeat(block.level)+" "+literal(block.text) : prose(block.text)]};
  }

  // Source ranges follow the actual row, item or paragraph, even when the
  // next page extends the preceding block. Keep them outside the view model.
  static pageMarks(blocks, page, ranges) {
    const start = blocks.length;
    const last = blocks.at(-1);
    const entries = last?.rows || last?.list;
    const count = entries?.length;
    const tail = entries?.at(-1) || last;
    const text = tail?.text;
    const mark = key => ranges.set(key, {page, endPage:page});
    return end => {
      if (tail && text !== tail.text) ranges.get(tail).endPage = page;
      entries?.slice(count).forEach(mark);
      for (const block of blocks.slice(start)) (block.rows || block.list || [block]).forEach(mark);
      if (end?.skip) ranges.get(end.table.rows.at(-1)).endPage = page+1;
    };
  }

  static splitPassage(text, size, overlap) {
    const chars = Array.from(text);
    const parts = [];
    for (let start=0; start<chars.length;) {
      let end = Math.min(chars.length,start+size);
      if (end < chars.length) {
        const middle = start+Math.floor(size/2);
        let gap = end;
        while (gap > middle && !/\s/u.test(chars[gap])) gap--;
        if (gap > middle) end = gap;
      }
      const part = chars.slice(start,end).join("").trimEnd();
      if (part.trim()) parts.push(part);
      if (end === chars.length) break;
      start = end-overlap;
      while (start < end && !/\s/u.test(chars[start-1])) start++;
    }
    return parts;
  }

  static checkPassageLimits(size, overlap) {
    if (!Number.isInteger(size) || size < 200 || size > 1000 ||
        !Number.isInteger(overlap) || overlap < 0 || overlap > size/4) throw new RangeError("Invalid passage settings");
  }

  static passages(lines, size, overlap) {
    this.checkPassageLimits(size, overlap);
    const ranges = new Map();
    const {blocks} = this.prepare(lines, ranges);
    const passages = [];
    let section = "", sectionPage;
    const startPage = b => ranges.get(b?.rows?.[0] || b?.list?.[0] || b)?.page;
    for (const [index,block] of blocks.entries()) {
      const md = this.markdown(block);
      if (block.level) {
        section = md.lines[0];
        sectionPage = startPage(block);
        if (startPage(blocks[index+1]) !== sectionPage || blocks[index+1].level || section.length >= size/2) {
          for (const text of this.splitPassage(section,size,overlap)) passages.push({...ranges.get(block),text});
          section = "";
        }
        continue;
      }
      if (startPage(block) !== sectionPage) section = "";
      this.appendPassages(passages, block, md, section, {ranges, size, overlap});
    }
    return passages;
  }

  static appendPassages(passages, block, md, section, {ranges, size, overlap}) {
    const entries = block.rows || block.list || [block];
    let prefix = [section,md.header].filter(Boolean).join("\n");
    if (prefix) prefix += "\n";
    // Never spend the entire passage on a repeated context line.
    if (prefix.length > size/2) {
      md.lines[0] = prefix+md.lines[0];
      prefix = "";
    }
    let current;
    for (const [i,line] of md.lines.entries()) {
      const range = ranges.get(entries[i]);
      if (current && current.text.length+1+line.length <= size) {
        current.text += "\n"+line;
        current.endPage = range.endPage;
        continue;
      }
      for (const part of this.splitPassage(line, size-prefix.length, overlap)) {
        current = {...range, text:prefix+part};
        passages.push(current);
      }
    }
  }

  static prepare(lines, ranges) {
    const groups = this.groupPages(lines);
    const {repeated, pairs} = this.pagePatterns(groups);
    const doc = {blocks:[], count:0};
    const pages = Array.from(groups, ([page,fragments]) => ({page:+page, ...this.pageLayout(fragments, repeated)}));
    let carry;
    for (const [i,current] of pages.entries()) {
      doc.count += current.count;
      const next = pages[i+1];
      const adjacent = current.complete && next?.complete && next.page === current.page+1;
      const mark = ranges && this.pageMarks(doc.blocks,current.page,ranges);
      const end = current.raw != null
        ? this.readRaw(doc.blocks, current.raw, carry)
        : this.readPage(doc, current, carry, pairs, adjacent ? next.rows : null);
      if (mark) mark(end);
      carry = adjacent ? end : null;
    }
    return doc;
  }

  static listMarker(text) {
    const match = /^(?:(\d{1,9})([.)])(?:\s+|$)|[•◦▪‣●○■⁃∙]\s*|[-*+–](?:\s+|$))(.*)$/u.exec(text);
    if (!match) return null;
    return {number:match[1] ? Number(match[1]) : null, suffix:match[2], text:match[3]};
  }

  // A PDF can store the marker in its own box, or several levels in one box.
  static listLines(row) {
    const [cell, value] = row;
    if (row.length === 2 && cell.lines.length === 1 && this.listMarker(cell.lines[0])?.text === "") {
      return [[{...cell, lines:[cell.lines[0]+" "+value.lines.join(" ")]}]];
    }
    if (row.length !== 1 || !cell.lines.some(s => this.listMarker(s))) return [row];
    const step = (cell.bottom-cell.top)/cell.lines.length;
    return cell.lines.map((text,i) => [{
      ...cell, lines:[text], left:cell.left+cell.indents[i]*.01,
      top:cell.top+i*step, bottom:cell.top+(i+1)*step
    }]);
  }

  static listRows(rows) {
    const markers = rows.map(row => row.length === 1 && this.listMarker(row[0].lines[0]));
    for (const [i,marker] of markers.entries()) {
      if (!marker?.text) continue;
      // Isolated numbered headings precede form fields and must stay headings.
      if (marker.suffix === "." && this.upper(marker.text) && !markers[i-1] && !markers[i+1]) continue;
      rows[i][0].marker = marker;
    }
    return rows;
  }

  static nextNumber(levels, marker, left) {
    if (marker?.number == null || !marker.text) return null;
    let nearest;
    for (const level of levels) {
      if (level.number+1 !== marker.number || level.suffix !== marker.suffix) continue;
      if (!nearest || Math.abs(level.left-left) < Math.abs(nearest.left-left)) nearest = level;
    }
    return nearest;
  }

  // An explicit successor can return to any open parent, even if the new
  // page has a different margin. Shift the whole stack together.
  static resumeList(carry, row) {
    const state = carry?.listState;
    if (!state || row?.length !== 1) return null;
    const [cell] = row;
    const marker = cell.marker || this.listMarker(cell.lines[0]);
    const {levels} = state;
    const mixed = (cell.top == null) !== (carry.bottom == null);
    const successor = this.nextNumber(levels, marker, cell.left);
    if (successor && (mixed || Math.abs(cell.left-successor.left) <= .035)) {
      const shift = cell.left-successor.left;
      for (const level of levels) level.left += shift;
      cell.marker = marker;
      return state;
    }
    if (mixed || cell.top > .25 || carry.bottom < .70) return null;
    if (marker?.number === 1 && cell.left <= levels[0].left+.012) return null;
    return state;
  }

  static addListItem(blocks, cell, state) {
    const {left, marker} = cell;
    if (!state) {
      const block = {list:[]};
      blocks.push(block);
      state = {block, levels:[]};
    }
    const {levels, block} = state;
    while (levels.length && left < levels.at(-1).left-.012) levels.pop();
    if (!levels.length || left > levels.at(-1).left+.012) levels.push({left});
    Object.assign(levels.at(-1), {number:marker.number, suffix:marker.suffix});
    block.list.push({...marker, depth:levels.length-1});
    return state;
  }

  static readList(blocks, row, state) {
    if (row.length !== 1) return null;
    const [cell] = row;
    if (cell.marker) return this.addListItem(blocks, cell, state);
    if (!state || !cell.lines[0]) return null;
    const item = state.block.list.at(-1);
    const first = cell.lines[0];
    if (this.section(first) || this.clause(first) || this.label(first)) return null;
    const offset = cell.left-state.levels.at(-1).left;
    if (offset < -.012 || (offset < .012 && !this.continuesText(item.text, first) && !this.splitWord(item.text, first))) return null;
    for (const text of cell.lines) item.text = this.joinText(item.text, text);
    return state;
  }

  static readRaw(blocks, raw, carry) {
    let lines = raw.split(/\r\n?|\n/);
    if (!lines.some(s => this.listMarker(s.trim()))) {
      blocks.push({raw});
      return;
    }
    // Ignore page-edge blank lines while keeping indentation and internal gaps.
    lines = lines.slice(lines.findIndex(s => s.trim()), lines.findLastIndex(s => s.trim())+1);
    const rows = this.listRows(lines.map(s => [{lines:[s.trim()], left:this.indent(s)*.01}]));
    let state = this.resumeList(carry, rows[0]), pending = [];
    for (const [i,row] of rows.entries()) {
      if (row[0].marker && pending.length) {
        blocks.push({raw:pending.join("\n")});
        pending = [];
      }
      state = this.readList(blocks, row, state);
      if (!state) pending.push(lines[i]);
    }
    if (pending.length) blocks.push({raw:pending.join("\n")});
    return state ? {listState:state} : null;
  }

  static indent(line) {
    return line.match(/^\s*/)[0].replace(/\t/g,"    ").length;
  }

  static layoutRows(cells) {
    // The extractor may join a section title to the first cell directly below it.
    for (const cell of cells.slice()) {
      if (cell.lines.length > 1 && this.section(cell.lines[0]) && !cell.lines.slice(1).some(s => this.listMarker(s))) {
        const split = cell.top + (cell.bottom-cell.top) / cell.lines.length;
        cells.push({...cell, bottom:split, lines:[cell.lines.shift()], indents:[cell.indents.shift()]});
        cell.top = split;
      }
    }
    return this.listRows(this.alignedRows(cells).flatMap(row => this.listLines(row)));
  }

  static alignedRows(cells) {
    // A small offset is common between the baselines of adjacent columns.
    const rows = [];
    for (const cell of cells.sort((a,b) => a.top-b.top)) {
      const first = rows.at(-1)?.[0];
      if (!first || (cell.top-first.top > Math.min(.0045, (first.bottom-first.top)*.5) &&
          Math.abs(cell.bottom-first.bottom) > .003)) rows.push([]);
      rows.at(-1).push(cell);
    }
    for (const row of rows) row.sort((a,b) => a.left-b.left);
    return rows;
  }

  static addHeading(blocks, row, index) {
    if (row.length === 2 && this.clause(row[1].lines[0]) && row[1].right <= row[0].right &&
        Math.abs(row[0].left-row[1].left) < .012) row.reverse();
    const first = row[0];
    const parts = first.lines;
    const opening = parts[0];
    if (this.section(parts[0])) blocks.push({level:3, text:parts.shift()});
    else if (!index && first.top < .15 && this.upper(parts[0]) && parts[0].length >= 10 && !parts[0].endsWith(":") && !this.endsHyphen(parts[0]) &&
             (row.length === 1 || parts.length > 2)) {
      blocks.push({level:2, text:parts.shift()});
    }
    return opening;
  }

  static stackedField(row, below) {
    const [first] = row;
    const parts = first.lines;
    if (row.length !== 1 || below?.length !== 1 || parts.length !== 1 || below[0].lines.length !== 1) return false;
    if (below[0].marker) return false;
    const value = below[0].lines[0];
    return this.label(parts[0]) && !this.endsHyphen(parts[0]) && !this.clause(parts[0]) && !this.label(value) && !this.section(value) && value.length < 90 &&
      Math.abs(below[0].left-first.left) < .012 && below[0].top >= first.bottom && below[0].top-first.bottom < .012;
  }

  static addSummaryRow(blocks, row) {
    // Amount rows often include a separate currency symbol between label and number.
    const tail = row.slice(-3).map(c => c.lines.join(" "));
    if (tail.length === 3 && this.upper(tail[0]) && /^\p{Sc}$|^\p{Lu}{1,3}$/u.test(tail[1]) && /^[\d.,$%() -]+$/.test(tail[2])) {
      for (const cell of row.slice(0,-3)) this.paragraph(blocks, cell.lines.join(" "));
      this.field(blocks, tail[0], tail[1]+" "+tail[2]);
      return true;
    }
    if (row.length >= 3 && row.every(c => c.lines.length === 1 && !c.lines[0].includes(":"))) {
      this.paragraph(blocks, row.map(c => c.lines[0]).join("  ·  "));
      return true;
    }
    return false;
  }

  static previousLine(cell, previous, carry) {
    if (previous && cell.top >= previous.bottom-.002 && cell.top-previous.bottom < .009) return previous;
    return cell.top < .15 ? carry : null;
  }

  static continuation(row, opening, previous, carry) {
    const [cell] = row;
    if (row.length !== 1 || opening !== cell.lines[0] || this.section(opening)) return null;
    const source = this.previousLine(cell, previous, carry);
    if (!source || Math.abs(source.left-cell.left) >= .012) return null;
    if (this.splitWord(source.run.text, opening)) return source.run;
    if (this.label(opening) || !/^\p{L}/u.test(opening)) return null;
    if (source === previous || /^\p{Ll}/u.test(opening) || /\b(?:EL|LA|LOS|LAS)$/i.test(source.run.text)) return source.run;
    return null;
  }

  static addProse(blocks, text, run) {
    for (const line of text) {
      if (this.clause(line) || this.section(line)) {
        blocks.push({level:3, text:line});
        run = null;
      } else if (run) run.text = this.joinText(run.text, line);
      else {
        run = {text:line};
        blocks.push(run);
      }
    }
    return run;
  }

  static adjacentField(row, index) {
    const cell = row[index];
    const text = cell.lines;
    const next = row[index+1];
    return text.length === 1 && this.label(text[0]) && next && next.left >= cell.right-.012 &&
        next.left-cell.right < .2 && !next.lines[0].endsWith(":") &&
        (text[0].endsWith(":") || (row.length === 2 && !this.upper(next.lines[0])));
  }

  static addFieldOrText(blocks, row, index) {
    const cell = row[index];
    const text = cell.lines;
    const next = row[index+1];
    // A native fragment may contain the subtitle and the first field together.
    if (text.length > 2 && this.label(text.at(-2)) && !this.section(text.at(-2)) && !this.section(text.at(-1))) {
      this.paragraph(blocks, text.splice(0,text.length-2).join(" "));
    }
    if (text.length === 2 && this.label(text[0]) && !this.section(text[1])) {
      this.field(blocks, text[0], text[1]);
      return 1;
    }
    if (this.adjacentField(row, index)) {
      this.field(blocks, text[0], next.lines.join(" "));
      return 2;
    }
    const inline = text[0].match(/^(\p{L}[\p{L}\p{N} .()/-]{1,64}):\s*(?!\/)(\S.*)$/u);
    if (inline && text.length === 1) this.field(blocks, inline[1],inline[2]);
    else if (text.length > 2 && this.label(text[0])) {
      blocks.push({level:3, text:text[0]});
      this.paragraph(blocks, text.slice(1).join(" "));
    } else this.paragraph(blocks, text.join(" "));
    return 1;
  }

  static isBodyCell(blocks, row, cell) {
    const text = cell.lines;
    if (row.length === 1 && this.endsHyphen(text.at(-1))) return true;
    const prior = blocks.at(-1);
    const afterClause = prior?.level === 3 && this.clause(prior.text);
    const wide = cell.right-cell.left > .55 && text.some(line => line.length > 65);
    return wide && (afterClause || (row.length === 1 && !this.label(text[0])));
  }

  static readCells(blocks, row, run) {
    let lastBody;
    for (let j=0; j<row.length;) {
      const cell = row[j];
      const text = cell.lines;
      if (!text.length) {
        j++;
        continue;
      }
      const body = this.isBodyCell(blocks, row, cell);
      if (run || body || this.clause(text[0])) {
        const end = this.addProse(blocks, text, run);
        if (end && body && j === row.length-1) lastBody = {...cell, run:end};
        j++;
      } else {
        j += this.addFieldOrText(blocks, row, j);
      }
    }
    return lastBody;
  }

  static appendTable(doc, grid, rows, complete) {
    if (grid.table !== doc.blocks.at(-1)) doc.blocks.push(grid.table);
    if (grid.repeated) doc.count -= rows[0].reduce((n,c) => n + [...c.lines[0]].length, 0);
    const lastRow = rows[grid.end];
    if (complete && grid.end === rows.length-1 && lastRow[0].bottom > .80) {
      return {table:grid.table, headers:grid.headers, lastRow, skip:grid.skip};
    }
    return null;
  }

  static readBody(blocks, row, opening, previous, carry) {
    const run = this.continuation(row, opening, previous, carry?.run ? carry : null);
    return this.readCells(blocks, row, run && !/[.!?:;\u2026]$/.test(run.text) ? run : null);
  }

  static readPage(doc, {rows, complete}, carry, pairs, next) {
    const {blocks} = doc;
    const body = complete ? rows.filter(r => r[0].bottom > .045 && r[0].top < .95) : [];
    let lastBody, pageEnd, list = this.resumeList(carry, rows[0]);
    for (let i=0; i<rows.length; i++) {
      const row = rows[i];
      const previous = lastBody;
      lastBody = null;
      if (i && row[0].top > rows[i-1][0].bottom+.025) list = null;
      list = this.readList(blocks, row, list);
      if (list) continue;
      const opening = this.addHeading(blocks, row, i);
      const grid = this.tableAt(rows, i, carry, pairs, next);
      if (grid) {
        pageEnd = this.appendTable(doc, grid, rows, complete);
        i = grid.end;
        continue;
      }
      if (this.stackedField(row, rows[i+1])) {
        this.field(blocks, row[0].lines[0], rows[i+1][0].lines[0]);
        i++;
        continue;
      }
      if (this.addSummaryRow(blocks, row)) continue;
      lastBody = this.readBody(blocks, row, opening, previous, row === body[0] ? carry : null);
      if (lastBody && row.length === 1 && row === body.at(-1) && lastBody.bottom > .82) pageEnd = lastBody;
    }
    if (list) return {listState:list, bottom:rows.at(-1)[0].bottom};
    return pageEnd;
  }
};
