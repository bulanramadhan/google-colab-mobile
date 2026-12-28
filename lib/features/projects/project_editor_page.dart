import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path/path.dart' as p;

import 'syntax_highlighting_controller.dart';

class ProjectEditorPage extends StatefulWidget {
  const ProjectEditorPage({super.key, required this.file});

  final File file;

  @override
  State<ProjectEditorPage> createState() => _ProjectEditorPageState();
}

class _ProjectEditorPageState extends State<ProjectEditorPage> {
  late final SyntaxHighlightingController _controller;
  final _editorScrollController = ScrollController();
  final _gutterScrollController = ScrollController();
  final _focusNode = FocusNode();
  bool _loading = true;
  bool _saving = false;
  bool _dirty = false;
  bool _showLineNumbers = true;
  String _savedText = '';
  String _observedText = '';
  TextSelection _observedSelection = const TextSelection.collapsed(offset: 0);
  String? _error;
  double _fontSize = 13;

  @override
  void initState() {
    super.initState();
    _controller = SyntaxHighlightingController();
    _controller.fileName = p.basename(widget.file.path);
    _load();
    _controller.addListener(() {
      if (!_loading && mounted) {
        final currentText = _controller.text;
        final currentSelection = _controller.selection;
        final textChanged = currentText != _observedText;
        final selectionChanged = currentSelection != _observedSelection;
        final dirty = currentText != _savedText;
        if (textChanged || selectionChanged || _dirty != dirty) {
          _observedText = currentText;
          _observedSelection = currentSelection;
          setState(() => _dirty = dirty);
        }
      }
    });
  }

  Future<void> _load() async {
    try {
      _controller.text = await widget.file.readAsString();
      _savedText = _controller.text;
      _observedText = _controller.text;
      _observedSelection = _controller.selection;
    } catch (error) {
      _error = error.toString();
    }
    if (mounted) setState(() => _loading = false);
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      await widget.file.writeAsString(_controller.text, flush: true);
      _savedText = _controller.text;
      if (mounted) {
        setState(() {
          _saving = false;
          _dirty = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('File saved')),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not save file: $error')),
        );
      }
    }
  }

  int get _lineCount => '\n'.allMatches(_controller.text).length + 1;

  void _findNext(String query) {
    if (query.isEmpty) return;
    final source = _controller.text;
    final start = _controller.selection.isValid
        ? _controller.selection.end
        : 0;
    var index = source.indexOf(query, start);
    if (index < 0) index = source.indexOf(query);
    if (index < 0) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No matching text found')),
      );
      return;
    }
    _controller.selection = TextSelection(
      baseOffset: index,
      extentOffset: index + query.length,
    );
    _focusNode.requestFocus();
  }

  void _replaceCurrent(String query, String replacement) {
    if (query.isEmpty) return;
    final selection = _controller.selection.isValid
        ? _controller.selection
        : const TextSelection.collapsed(offset: 0);
    if (selection.isValid &&
        selection.start >= 0 &&
        selection.end <= _controller.text.length &&
        _controller.text.substring(selection.start, selection.end) == query) {
      _controller.value = _controller.value.copyWith(
        text: _controller.text.replaceRange(selection.start, selection.end, replacement),
        selection: TextSelection.collapsed(offset: selection.start + replacement.length),
        composing: TextRange.empty,
      );
    } else {
      _findNext(query);
    }
  }

  void _replaceAll(String query, String replacement) {
    if (query.isEmpty) return;
    final count = query.allMatches(_controller.text).length;
    if (count == 0) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No matching text found')),
      );
      return;
    }
    final updated = _controller.text.replaceAll(query, replacement);
    _controller.value = TextEditingValue(
      text: updated,
      selection: TextSelection.collapsed(offset: updated.length),
    );
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('Replaced $count occurrence(s)')),
    );
  }

  Future<void> _showSearch() async {
    final findController = TextEditingController();
    final replaceController = TextEditingController();
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Find and replace'),
        content: SizedBox(
          width: 420,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: findController,
                autofocus: true,
                decoration: const InputDecoration(
                  labelText: 'Find',
                  prefixIcon: Icon(Icons.search),
                ),
                onSubmitted: (_) => _findNext(findController.text),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: replaceController,
                decoration: const InputDecoration(
                  labelText: 'Replace with',
                  prefixIcon: Icon(Icons.find_replace),
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('Close'),
          ),
          TextButton(
            onPressed: () => _findNext(findController.text),
            child: const Text('Find next'),
          ),
          TextButton(
            onPressed: () => _replaceCurrent(findController.text, replaceController.text),
            child: const Text('Replace'),
          ),
          FilledButton(
            onPressed: () => _replaceAll(findController.text, replaceController.text),
            child: const Text('Replace all'),
          ),
        ],
      ),
    );
    findController.dispose();
    replaceController.dispose();
  }

  Future<void> _goToLine() async {
    final lineController = TextEditingController();
    final line = await showDialog<int>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Go to line'),
        content: TextField(
          controller: lineController,
          autofocus: true,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(labelText: 'Line (1–$_lineCount)'),
          onSubmitted: (_) {
            final value = int.tryParse(lineController.text);
            if (value != null) Navigator.pop(dialogContext, value);
          },
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogContext), child: const Text('Cancel')),
          FilledButton(
            onPressed: () {
              final value = int.tryParse(lineController.text);
              if (value != null) Navigator.pop(dialogContext, value);
            },
            child: const Text('Go'),
          ),
        ],
      ),
    );
    lineController.dispose();
    if (line == null) return;
    final target = line.clamp(1, _lineCount).toInt();
    var offset = 0;
    for (var current = 1; current < target; current++) {
      final next = _controller.text.indexOf('\n', offset);
      if (next < 0) break;
      offset = next + 1;
    }
    _controller.selection = TextSelection.collapsed(offset: offset);
    _focusNode.requestFocus();
  }


  KeyEventResult _handleEditorKey(FocusNode node, KeyEvent event) {
    if (event is! KeyDownEvent) return KeyEventResult.ignored;
    final keyboard = HardwareKeyboard.instance;
    final control = keyboard.isControlPressed || keyboard.isMetaPressed;
    final shift = keyboard.isShiftPressed;
    if (control && event.logicalKey == LogicalKeyboardKey.keyS) {
      _save();
      return KeyEventResult.handled;
    }
    if (control && event.logicalKey == LogicalKeyboardKey.keyF) {
      _showSearch();
      return KeyEventResult.handled;
    }
    if (control && event.logicalKey == LogicalKeyboardKey.slash) {
      _toggleComment();
      return KeyEventResult.handled;
    }
    if (control && event.logicalKey == LogicalKeyboardKey.keyD) {
      _duplicateLine();
      return KeyEventResult.handled;
    }
    if (control && shift &&
        event.logicalKey == LogicalKeyboardKey.keyK) {
      _deleteLine();
      return KeyEventResult.handled;
    }
    if (control && event.logicalKey == LogicalKeyboardKey.keyL) {
      _goToLine();
      return KeyEventResult.handled;
    }
    if (event.logicalKey == LogicalKeyboardKey.tab) {
      _indentSelection(outdent: shift);
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  int _lineStart(int offset) {
    final safeOffset = offset.clamp(0, _controller.text.length).toInt();
    if (safeOffset == 0) return 0;
    final index = _controller.text.lastIndexOf('\n', safeOffset - 1);
    return index < 0 ? 0 : index + 1;
  }

  int _lineEnd(int offset) {
    final safeOffset = offset.clamp(0, _controller.text.length).toInt();
    final index = _controller.text.indexOf('\n', safeOffset);
    return index < 0 ? _controller.text.length : index;
  }

  void _indentSelection({required bool outdent}) {
    final selection = _controller.selection.isValid
        ? _controller.selection
        : const TextSelection.collapsed(offset: 0);
    final start = _lineStart(selection.start);
    final end = _lineEnd(selection.end);
    final source = _controller.text;
    final block = source.substring(start, end);
    final lines = block.split('\n');
    final transformed = lines.map((line) {
      if (outdent) {
        if (line.startsWith('  ')) return line.substring(2);
        if (line.startsWith('\t')) return line.substring(1);
        return line;
      }
      return '  $line';
    }).join('\n');
    final delta = transformed.length - block.length;
    if (delta == 0) return;
    final transformedLines = transformed.split('\n');
    int mapOffset(int offset) {
      if (offset < start) return offset;
      if (offset > end) return offset + delta;
      var oldLineStart = 0;
      var newLineStart = 0;
      for (var index = 0; index < lines.length; index++) {
        final oldLine = lines[index];
        final newLine = transformedLines[index];
        final oldLineEnd = oldLineStart + oldLine.length;
        if (offset <= start + oldLineEnd) {
          var localOffset = offset - start - oldLineStart;
          if (outdent) {
            final removed = oldLine.length - newLine.length;
            localOffset = (localOffset - removed).clamp(0, newLine.length).toInt();
          } else {
            localOffset = (localOffset + 2).clamp(0, newLine.length).toInt();
          }
          return start + newLineStart + localOffset;
        }
        oldLineStart += oldLine.length + 1;
        newLineStart += newLine.length + 1;
      }
      return start + transformed.length;
    }

    _controller.value = _controller.value.copyWith(
      text: source.replaceRange(start, end, transformed),
      selection: TextSelection(
        baseOffset: mapOffset(selection.baseOffset),
        extentOffset: mapOffset(selection.extentOffset),
      ),
      composing: TextRange.empty,
    );
    _focusNode.requestFocus();
  }

  void _toggleComment() {
    final language = _controller.language;
    final prefix = switch (language) {
      'python' || 'bash' || 'yaml' || 'ruby' || 'toml' || 'ini' => '# ',
      'html' || 'markdown' => '<!-- ',
      'css' => '/* ',
      'sql' => '-- ',
      _ => '// ',
    };
    final suffix = switch (language) {
      'html' || 'markdown' => ' -->',
      'css' => ' */',
      _ => '',
    };
    final selection = _controller.selection.isValid
        ? _controller.selection
        : const TextSelection.collapsed(offset: 0);
    final start = _lineStart(selection.start);
    final end = _lineEnd(selection.end);
    final source = _controller.text;
    final block = source.substring(start, end);
    final lines = block.split('\n');
    final uncomment = lines.where((line) => line.trim().isNotEmpty).isNotEmpty &&
        lines.where((line) => line.trim().isNotEmpty).every((line) => line.trimLeft().startsWith(prefix.trim()));
    final updated = lines.map((line) {
      if (line.trim().isEmpty) return line;
      if (uncomment) {
        final leading = line.length - line.trimLeft().length;
        var value = line.substring(leading);
        if (value.startsWith(prefix.trim())) {
          value = value.substring(prefix.trim().length);
          if (value.startsWith(' ')) value = value.substring(1);
        }
        if (suffix.isNotEmpty && value.endsWith(suffix)) {
          value = value.substring(0, value.length - suffix.length);
        }
        return line.substring(0, leading) + value;
      }
      return '$prefix$line$suffix';
    }).join('\n');
    final delta = updated.length - block.length;
    final updatedLines = updated.split('\n');
    int mapOffset(int offset) {
      if (offset < start) return offset;
      if (offset > end) return offset + delta;
      var oldLineStart = 0;
      var newLineStart = 0;
      for (var index = 0; index < lines.length; index++) {
        final oldLine = lines[index];
        final newLine = updatedLines[index];
        final oldLineEnd = oldLineStart + oldLine.length;
        if (offset <= start + oldLineEnd) {
          final originalLocal = offset - start - oldLineStart;
          var local = originalLocal;
          if (oldLine.trim().isNotEmpty) {
            if (uncomment) {
              final leading = oldLine.length - oldLine.trimLeft().length;
              var removedPrefix = prefix.trim().length;
              if (oldLine.substring(leading).startsWith(prefix.trim()) &&
                  oldLine.substring(leading + removedPrefix).startsWith(' ')) {
                removedPrefix++;
              }
              if (originalLocal > leading) {
                local = originalLocal <= leading + removedPrefix
                    ? leading
                    : originalLocal - removedPrefix;
              }
              if (suffix.isNotEmpty && oldLine.endsWith(suffix)) {
                final suffixStart = oldLine.length - suffix.length;
                if (originalLocal > suffixStart) {
                  local -= suffix.length;
                }
              }
            } else {
              local += prefix.length;
            }
          }
          local = local.clamp(0, newLine.length).toInt();
          return start + newLineStart + local;
        }
        oldLineStart += oldLine.length + 1;
        newLineStart += newLine.length + 1;
      }
      return start + updated.length;
    }

    _controller.value = _controller.value.copyWith(
      text: source.replaceRange(start, end, updated),
      selection: TextSelection(
        baseOffset: mapOffset(selection.baseOffset),
        extentOffset: mapOffset(selection.extentOffset),
      ),
      composing: TextRange.empty,
    );
    _focusNode.requestFocus();
  }

  void _duplicateLine() {
    final selection = _controller.selection.isValid
        ? _controller.selection
        : const TextSelection.collapsed(offset: 0);
    final start = _lineStart(selection.start);
    final end = _lineEnd(selection.end);
    final source = _controller.text;
    final line = source.substring(start, end);
    final insertAt = end < source.length ? end + 1 : end;
    final insertion = end < source.length ? '$line\n' : '\n$line';
    final updated = source.replaceRange(insertAt, insertAt, insertion);
    _controller.value = TextEditingValue(
      text: updated,
      selection: TextSelection.collapsed(offset: insertAt + insertion.length),
    );
    _focusNode.requestFocus();
  }

  void _deleteLine() {
    final selection = _controller.selection.isValid
        ? _controller.selection
        : const TextSelection.collapsed(offset: 0);
    final start = _lineStart(selection.start);
    var end = _lineEnd(selection.end);
    if (end < _controller.text.length) {
      end++;
    } else if (start > 0) {
      final previous = _controller.text.lastIndexOf('\n', start - 2);
      final newStart = previous < 0 ? 0 : previous + 1;
      _controller.value = TextEditingValue(
        text: _controller.text.replaceRange(newStart, end, ''),
        selection: TextSelection.collapsed(offset: newStart),
      );
      _focusNode.requestFocus();
      return;
    }
    _controller.value = TextEditingValue(
      text: _controller.text.replaceRange(start, end, ''),
      selection: TextSelection.collapsed(offset: start),
    );
    _focusNode.requestFocus();
  }

  ({int line, int column}) get _cursorPosition {
    final offset = _controller.selection.isValid ? _controller.selection.extentOffset : 0;
    final safeOffset = offset.clamp(0, _controller.text.length).toInt();
    final before = _controller.text.substring(0, safeOffset);
    final line = '\n'.allMatches(before).length + 1;
    final lastBreak = before.lastIndexOf('\n');
    return (line: line, column: safeOffset - lastBreak);
  }

  Future<bool> _confirmLeave() async {
    if (!_dirty) return true;
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Discard unsaved changes?'),
            content: const Text('Your latest edits have not been saved.'),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Keep editing'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Discard'),
              ),
            ],
          ),
        ) ??
        false;
  }

  @override
  void dispose() {
    _controller.dispose();
    _editorScrollController.dispose();
    _gutterScrollController.dispose();
    _focusNode.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final name = p.basename(widget.file.path);
    final lines = _lineCount;
    return PopScope(
      canPop: !_dirty,
      onPopInvokedWithResult: (didPop, result) async {
        if (didPop) return;
        final navigator = Navigator.of(context);
        if (await _confirmLeave() && mounted) {
          navigator.pop();
        }
      },
      child: Scaffold(
        appBar: AppBar(
          title: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(name, maxLines: 1, overflow: TextOverflow.ellipsis),
              Text(
                '${_controller.language.toUpperCase()} · $lines lines${_dirty ? ' · Unsaved' : ''}',
                style: Theme.of(context).textTheme.labelSmall,
              ),
            ],
          ),
          actions: [
            IconButton(
              tooltip: 'Find and replace',
              onPressed: _loading || _error != null ? null : _showSearch,
              icon: const Icon(Icons.search_rounded),
            ),
            IconButton(
              tooltip: 'Go to line',
              onPressed: _loading || _error != null ? null : _goToLine,
              icon: const Icon(Icons.pin_outlined),
            ),
            PopupMenuButton<String>(
              tooltip: 'Editor settings',
              onSelected: (value) {
                setState(() {
                  if (value == 'smaller') _fontSize = (_fontSize - 1).clamp(10, 24).toDouble();
                  if (value == 'larger') _fontSize = (_fontSize + 1).clamp(10, 24).toDouble();
                  if (value == 'gutter') _showLineNumbers = !_showLineNumbers;
                });
              },
              itemBuilder: (_) => [
                PopupMenuItem(value: 'smaller', child: Text('Decrease text size  ($_fontSize)')),
                const PopupMenuItem(value: 'larger', child: Text('Increase text size')),
                PopupMenuItem(
                  value: 'gutter',
                  child: Text(_showLineNumbers ? 'Hide line numbers' : 'Show line numbers'),
                ),
              ],
            ),
            IconButton(
              tooltip: 'Save file',
              onPressed: _saving || _loading || _error != null ? null : _save,
              icon: _saving
                  ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.save_rounded),
            ),
          ],
        ),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null
                ? Center(child: Text('Could not open file: $_error'))
                : Column(
                    children: [
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                        color: Theme.of(context).colorScheme.surfaceContainer,
                        child: Row(
                          children: [
                            Icon(Icons.code_rounded, size: 16, color: Theme.of(context).colorScheme.primary),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                '${_controller.language} · Auto indent · Syntax highlighting',
                                style: const TextStyle(fontSize: 12),
                              ),
                            ),
                            Text('$lines lines', style: Theme.of(context).textTheme.labelSmall),
                          ],
                        ),
                      ),
                      SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                        child: Row(
                          children: [
                            IconButton(
                              tooltip: 'Comment / uncomment',
                              visualDensity: VisualDensity.compact,
                              onPressed: _toggleComment,
                              icon: const Icon(Icons.comment_outlined),
                            ),
                            IconButton(
                              tooltip: 'Outdent selection',
                              visualDensity: VisualDensity.compact,
                              onPressed: () => _indentSelection(outdent: true),
                              icon: const Icon(Icons.format_indent_decrease),
                            ),
                            IconButton(
                              tooltip: 'Indent selection',
                              visualDensity: VisualDensity.compact,
                              onPressed: () => _indentSelection(outdent: false),
                              icon: const Icon(Icons.format_indent_increase),
                            ),
                            IconButton(
                              tooltip: 'Duplicate line',
                              visualDensity: VisualDensity.compact,
                              onPressed: _duplicateLine,
                              icon: const Icon(Icons.content_copy_rounded),
                            ),
                            IconButton(
                              tooltip: 'Delete line',
                              visualDensity: VisualDensity.compact,
                              onPressed: _deleteLine,
                              icon: const Icon(Icons.delete_outline_rounded),
                            ),
                          ],
                        ),
                      ),
                      Expanded(
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            if (_showLineNumbers)
                              Container(
                                width: 48,
                                color: Theme.of(context).colorScheme.surfaceContainerLow,
                                child: ListView.builder(
                                  controller: _gutterScrollController,
                                  padding: const EdgeInsets.only(top: 14, bottom: 24),
                                  itemCount: lines,
                                  itemBuilder: (context, index) => SizedBox(
                                    height: 21 * (_fontSize / 13),
                                    child: Text(
                                      '${index + 1}',
                                      textAlign: TextAlign.right,
                                      style: TextStyle(
                                        fontFamily: 'monospace',
                                        fontSize: _fontSize,
                                        color: Theme.of(context).colorScheme.onSurfaceVariant,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            Expanded(
                              child: Focus(
                                onKeyEvent: _handleEditorKey,
                                child: NotificationListener<ScrollNotification>(
                                onNotification: (notification) {
                                  if (_gutterScrollController.hasClients) {
                                    final position = _gutterScrollController.position;
                                    final target = notification.metrics.pixels.clamp(0.0, position.maxScrollExtent).toDouble();
                                    if ((position.pixels - target).abs() > 0.5) _gutterScrollController.jumpTo(target);
                                  }
                                  return false;
                                },
                                child: TextField(
                                controller: _controller,
                                focusNode: _focusNode,
                                scrollController: _editorScrollController,
                                inputFormatters: [const _EditorInputFormatter()],
                                expands: true,
                                minLines: null,
                                maxLines: null,
                                scrollPadding: const EdgeInsets.all(24),
                                keyboardType: TextInputType.multiline,
                                textAlignVertical: TextAlignVertical.top,
                                style: TextStyle(
                                  fontFamily: 'monospace',
                                  fontSize: _fontSize,
                                  height: 21 / _fontSize,
                                ),
                                decoration: const InputDecoration(
                                  border: InputBorder.none,
                                  contentPadding: EdgeInsets.fromLTRB(12, 12, 16, 24),
                                ),
                                ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                        color: Theme.of(context).colorScheme.surfaceContainer,
                        child: Row(
                          children: [
                            Text(
                              'Ln ${_cursorPosition.line}, Col ${_cursorPosition.column}',
                              style: Theme.of(context).textTheme.labelSmall?.copyWith(fontFamily: 'monospace'),
                            ),
                            const Spacer(),
                            Text(
                              _dirty ? 'Modified' : 'Saved',
                              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                                color: _dirty ? Theme.of(context).colorScheme.tertiary : Theme.of(context).colorScheme.onSurfaceVariant,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
      ),
    );
  }
}

class _EditorInputFormatter extends TextInputFormatter {
  const _EditorInputFormatter();

  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    if (!newValue.composing.isCollapsed ||
        !oldValue.composing.isCollapsed ||
        newValue.selection.baseOffset != newValue.selection.extentOffset) {
      return newValue;
    }

    final oldText = oldValue.text;
    final newText = newValue.text;
    final cursor = newValue.selection.extentOffset;
    if (cursor < 1 || cursor > newText.length) return newValue;
    if (newText.length == oldText.length + 1 &&
        newText[cursor - 1] == '\n') {
      final before = newText.substring(0, cursor - 1);
      final previousLine = before.split('\n').last;
      final indent = RegExp(r'^\s*').firstMatch(previousLine)?.group(0) ?? '';
      final trimmed = previousLine.trimRight();
      final extra = RegExp(r'[\{\[\(:]\s*$').hasMatch(trimmed) ? '  ' : '';
      final insertion = indent + extra;
      if (insertion.isNotEmpty) {
        final text = newText.replaceRange(cursor, cursor, insertion);
        return newValue.copyWith(
          text: text,
          selection: TextSelection.collapsed(offset: cursor + insertion.length),
          composing: TextRange.empty,
        );
      }
    }

    if (newText.length == oldText.length + 1) {
      final inserted = newText[cursor - 1];
      const pairs = {'(': ')', '[': ']', '{': '}', '"': '"', "'": "'"};
      final closing = pairs[inserted];
      if (closing != null &&
          (cursor == newText.length || newText[cursor] != closing)) {
        final text = newText.replaceRange(cursor, cursor, closing);
        return newValue.copyWith(
          text: text,
          selection: TextSelection.collapsed(offset: cursor),
          composing: TextRange.empty,
        );
      }
    }
    return newValue;
  }
}
