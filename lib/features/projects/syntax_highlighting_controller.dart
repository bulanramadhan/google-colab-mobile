import 'package:flutter/material.dart';

class SyntaxHighlightingController extends TextEditingController {
  SyntaxHighlightingController({super.text});

  static const _keywords = <String, String>{
    'dart': 'abstract as assert async await break case catch class const continue covariant default deferred do dynamic else enum export extends extension external factory false final finally for Function get hide if implements import in interface is late library mixin new null on operator part required rethrow return set show static super switch sync this throw true try typedef var void while with yield',
    'python': 'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda nonlocal not or pass raise return True try while with yield None self',
    'javascript': 'async await break case catch class const continue debugger default delete do else export extends false finally for from function get if import in instanceof let new null of return set static super switch this throw true try typeof var void while with yield',
    'typescript': 'abstract any as asserts async await bigint boolean break case catch class const constructor continue declare default delete do else enum export extends false finally for from function get if implements import in infer instanceof interface is keyof let module namespace never new null number object of package private protected public readonly require return set static string super switch symbol this throw true try type typeof undefined unique unknown var void while with yield',
    'java': 'abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null',
    'kotlin': 'as break class continue do else false for fun if in interface is null object package return super this throw true try typealias typeof val var when while',
    'bash': 'if then else elif fi for while do done case esac function in select until time coproc return exit export local readonly declare typeset source alias unalias cd pwd read echo printf set unset shift trap wait exec eval',
    'json': 'true false null',
    'yaml': 'true false null yes no on off',
    'sql': 'add all alter and as asc begin between by case cast check column commit constraint create cross current_date current_time database default delete desc distinct drop else end except exists foreign from full group having in index inner insert into is join key left like limit not null offset on or order outer primary references right rollback row select set table then transaction union unique update values view when where',
    'html': '',
    'css': '',
    'markdown': '',
    'rust': 'as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while',
    'go': 'break case chan const continue default defer else fallthrough for func go goto if import interface map package range return select struct switch type var true false nil',
    'c': 'auto break case char const continue default do double else enum extern float for goto if inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while _Bool _Complex',
    'cpp': 'alignas alignof asm auto bool break case catch char class const constexpr continue decltype default delete do double else enum explicit export extern false float for friend goto if inline int long mutable namespace new noexcept nullptr operator private protected public register return short signed sizeof static static_assert struct switch template this throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while',
    'ruby': 'alias and begin break case class def defined do else elsif end ensure false for if in module next nil not or redo rescue retry return self super then true undef unless until when while yield',
    'php': 'abstract and array as break callable case catch class clone const continue declare default do echo else elseif empty enddeclare endfor endforeach endif endswitch endwhile eval exit extends final finally for foreach function global if implements include include_once instanceof interface isset list namespace new or print private protected public require require_once return static switch throw trait try unset use var while xor yield true false null',
    'toml': 'true false',
    'ini': 'true false yes no on off',
  };

  String get language {
    final name = (fileName ?? '').toLowerCase();
    if (name == 'dockerfile' || name == 'makefile' || name == '.env') return 'bash';
    final extension = name.contains('.') ? name.split('.').last : '';
    const map = {
      'dart': 'dart', 'py': 'python', 'pyw': 'python',
      'js': 'javascript', 'jsx': 'javascript', 'mjs': 'javascript', 'cjs': 'javascript',
      'ts': 'typescript', 'tsx': 'typescript',
      'java': 'java', 'kt': 'kotlin', 'kts': 'kotlin',
      'sh': 'bash', 'bash': 'bash', 'zsh': 'bash',
      'json': 'json', 'ipynb': 'json', 'yaml': 'yaml', 'yml': 'yaml',
      'sql': 'sql', 'html': 'html', 'htm': 'html',
      'css': 'css', 'scss': 'css', 'xml': 'html', 'md': 'markdown', 'rs': 'rust', 'go': 'go', 'c': 'c', 'h': 'c', 'cc': 'cpp', 'cpp': 'cpp', 'cxx': 'cpp', 'hpp': 'cpp', 'hh': 'cpp', 'rb': 'ruby', 'php': 'php', 'toml': 'toml', 'ini': 'ini', 'gradle': 'java', 'properties': 'ini', 'mod': 'go', 'sum': 'plain text', 'dockerfile': 'bash',
    };
    return map[extension] ?? 'plain text';
  }

  String? fileName;

  @override
  TextSpan buildTextSpan({
    required BuildContext context,
    TextStyle? style,
    required bool withComposing,
  }) {
    final theme = Theme.of(context).colorScheme;
    final base = (style ?? const TextStyle()).copyWith(color: theme.onSurface);
    final source = text;
    if (source.isEmpty) return TextSpan(style: base, text: '');

    final languageName = language;
    final words = _keywords[languageName] ?? '';
    final keywordPattern = words.isEmpty
        ? r'(?!)'
        : r'\b(?:' + words.split(' ').join('|') + r')\b';
    final pattern = RegExp(
      r'''//[^\n]*|/\*[\s\S]*?\*/|#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\x60(?:\\.|[^\x60\\])*\x60|<\/?[A-Za-z][^>]*>|''' +
          keywordPattern +
          r'''\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()|(?:==|!=|<=|>=|=>|->|\+\+|--|&&|\|\||[+*/%=<>!&|^~-])''',
      multiLine: true,
    );

    final spans = <TextSpan>[];
    var cursor = 0;
    for (final match in pattern.allMatches(source)) {
      if (match.start > cursor) {
        spans.add(TextSpan(text: source.substring(cursor, match.start), style: base));
      }
      final token = match.group(0)!;
      Color color;
      if (token.startsWith('//') || token.startsWith('/*') ||
          (token.startsWith('#') && languageName != 'css' && languageName != 'html')) {
        color = theme.outline;
      } else if (token.startsWith('"') || token.startsWith("'") || token.startsWith('`')) {
        color = theme.tertiary;
      } else if (token.startsWith('<') && languageName == 'html') {
        color = theme.primary;
      } else if (RegExp(r'^\d').hasMatch(token)) {
        color = theme.secondary;
      } else if (words.isNotEmpty && RegExp(keywordPattern).hasMatch(token)) {
        color = theme.primary;
      } else {
        color = theme.tertiary;
      }
      spans.add(TextSpan(text: token, style: base.copyWith(color: color)));
      cursor = match.end;
    }
    if (cursor < source.length) {
      spans.add(TextSpan(text: source.substring(cursor), style: base));
    }
    return TextSpan(style: base, children: spans);
  }
}
