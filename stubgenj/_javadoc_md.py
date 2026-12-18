"""
Markdown docstrings read directly from the Javadoc HTML pages.

The default docstring pipeline relies on the JavadocExtractor of JPype, which flattens the Javadoc to text: links are
lost, the documentation of all the overloads of a method comes in a single block that has to be split again, and code
samples lose their markup. This module reads the HTML pages produced by the javadoc tool instead (layout of JDK 11 and
later, where every member has a ``<section class="detail" id="name(erased.Types)">``), which gives for free:

 - one documentation block per overload, found by its exact signature (no heuristic splitting),
 - the parameter names of every overload,
 - links, resolved by the javadoc tool, written as Markdown links when the URL of the Javadoc is known.

Only this module depends on ``beautifulsoup4`` and ``lxml`` (the ``markdown`` extra of stubgenj).
"""
import posixpath
import re
import textwrap
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote, unquote

from bs4 import BeautifulSoup, NavigableString, Tag

BLOCK_TAGS = {'p', 'ul', 'ol', 'pre', 'dl', 'table', 'blockquote', 'div',
              'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr'}
RAW_INLINE_TAGS = {'sup', 'sub', 'small', 'u', 's', 'kbd', 'var'}

# Sections of the member notes, by Javadoc label. Entries of the "named" ones are written "name: description",
# following the Google docstring style that IDEs and documentation generators understand.
SECTION_TITLES = {'Throws': 'Raises', 'See Also': 'See also'}
NAMED_SECTIONS = {'Parameters', 'Type Parameters', 'Throws'}
# Inheritance details that the Python class hierarchy already shows, and authors
SKIPPED_SECTIONS = {'Author', 'Specified by', 'Overrides'}

# A link resolver maps the href found in a Javadoc page to the URL to write, or None to keep only the text.
LinkResolver = Callable[[str], Optional[str]]


def escape(text: str) -> str:
    """
    Escape the characters of plain text that Markdown would interpret.

    >>> escape('a List<T> of FIFTIES_EPOCH, *stars* and m[i]')
    'a List\\\\<T> of FIFTIES_EPOCH, \\\\*stars\\\\* and m\\\\[i\\\\]'
    """
    # brackets too: "a[i][0]" must not be read as a link reference
    text = re.sub(r'([\\`*<\[\]])', r'\\\1', text)
    # an underscore inside a word is not an emphasis marker
    return re.sub(r'(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])', r'\\_', text)


def codeSpan(text: str) -> str:
    text = re.sub(r'\s+', ' ', text)
    if not text.strip():
        return text
    fence = '`'
    while fence in text:
        fence += '`'
    pad = ' ' if text.startswith('`') or text.endswith('`') else ''
    return f'{fence}{pad}{text}{pad}{fence}'


def indent(text: str, prefix: str = '    ') -> str:
    return '\n'.join(prefix + line if line.strip() else '' for line in text.split('\n'))


class JavadocConverter:
    """ Converts Javadoc HTML elements to Markdown, rewriting the links on the way. """

    def __init__(self, resolveLink: LinkResolver):
        self.resolveLink = resolveLink

    def inline(self, node: Any, inCode: bool = False) -> str:
        """ Markdown for inline content, on a single line. """
        if isinstance(node, NavigableString):
            text = re.sub(r'\s+', ' ', str(node).replace('\xa0', ' ').replace('​', ''))
            return codeSpan(text) if inCode else escape(text)
        if not isinstance(node, Tag):
            return ''
        name = node.name
        if name in ('wbr', 'script', 'style'):
            return ''
        if name == 'br':
            return '<br>'
        if name == 'img':
            url = self.resolveLink(node.get('src', ''))
            alt = escape(node.get('alt', ''))
            return f'![{alt}]({url})' if url else alt
        if name in ('code', 'tt'):
            return self._children(node, True)
        if name == 'a':
            text = self._children(node, inCode).strip()
            url = self.resolveLink(node['href']) if node.get('href') else None
            return f'[{text}]({url})' if url and text else text
        if name in ('em', 'i', 'b', 'strong'):
            text = self._children(node, inCode)
            mark = '*' if name in ('em', 'i') else '**'
            stripped = text.strip()
            if not stripped:
                return text
            lead = text[:len(text) - len(text.lstrip())]
            trail = text[len(text.rstrip()):]
            return f'{lead}{mark}{stripped}{mark}{trail}'
        if name in RAW_INLINE_TAGS:
            return f'<{name}>{self._children(node, inCode)}</{name}>'
        if name in BLOCK_TAGS:
            # block content where only inline content is possible: flatten it
            return ' '.join(b.replace('\n', ' ') for b in self.blocks(node))
        return self._children(node, inCode)

    def _children(self, node: Tag, inCode: bool) -> str:
        return ''.join(self.inline(child, inCode) for child in node.children)

    def blocks(self, node: Tag) -> List[str]:
        """ Markdown blocks (paragraphs, lists, code...) for the content of an element. """
        out = []  # type: List[str]
        run = []  # type: List[str]

        def flush():
            text = re.sub(r' +', ' ', ''.join(run)).strip()
            del run[:]
            if text:
                out.append(text)

        for child in node.children:
            if isinstance(child, Tag) and child.name in BLOCK_TAGS:
                flush()
                out.extend(self._block(child))
            else:
                run.append(self.inline(child))
        flush()
        return out

    def markdown(self, node: Tag) -> str:
        return '\n\n'.join(self.blocks(node))

    def _block(self, node: Tag) -> List[str]:
        name = node.name
        if name in ('p', 'div'):
            return self.blocks(node)
        if name in ('ul', 'ol'):
            items = []
            for i, li in enumerate(node.find_all('li', recursive=False), start=1):
                items.append(self.listItem(self.blocks(li), '- ' if name == 'ul' else f'{i}. '))
            # a blank line between items as soon as one of them holds several blocks
            separator = '\n\n' if any('\n' in item for item in items) else '\n'
            return [separator.join(items)] if items else []
        if name == 'pre':
            code = textwrap.dedent(node.get_text().replace('\xa0', ' ').expandtabs()).strip('\n')
            code = '\n'.join(line.rstrip() for line in code.split('\n'))
            # samples in the Javadoc are Java; anything else is shown verbatim
            lang = 'java' if re.search(r'[;{}]\s*$', code, re.M) else 'text'
            fence = '```' if '```' not in code else '~~~~'
            return [f'{fence}{lang}\n{code}\n{fence}'] if code.strip() else []
        if name == 'dl':
            out = []
            for child in node.find_all(['dt', 'dd'], recursive=False):
                text = self.inline(child).strip()
                if text:
                    out.append(f'**{text}**' if child.name == 'dt' else f'- {text}')
            return out
        if name == 'blockquote':
            return [indent(self.markdown(node), '> ')]
        if name == 'table':
            for a in node.find_all('a', href=True):
                url = self.resolveLink(a['href'])
                if url:
                    a['href'] = url
                else:
                    a.unwrap()
            return [re.sub(r'\n\s*\n', '\n', str(node))]
        if name == 'hr':
            return ['---']
        # headings inside a description must not disturb the outline of the page it ends in
        text = self.inline(node).strip()
        return [f'**{text}**'] if text else []

    @staticmethod
    def listItem(blocks: List[str], marker: str = '- ') -> str:
        if not blocks:
            return marker.rstrip()
        text = marker + blocks[0].replace('\n', '\n    ')
        for block in blocks[1:]:
            text += '\n\n' + indent(block)
        return text


def splitTopLevel(text: str) -> List[str]:
    """
    Split a parameter list on the commas that are not inside generic type arguments.

    >>> splitTopLevel('Map<String, Double> values, int n')
    ['Map<String, Double> values', 'int n']
    """
    parts, depth, current = [], 0, ''
    for char in text:
        depth += char == '<'
        depth -= char == '>'
        if char == ',' and depth == 0:
            parts.append(current)
            current = ''
        else:
            current += char
    return [p.strip() for p in parts + [current] if p.strip()]


class MemberDoc:
    """ Documentation of one constructor or method overload. """
    __slots__ = ('doc', 'paramNames')

    def __init__(self, doc: str, paramNames: List[str]):
        self.doc = doc
        self.paramNames = paramNames


class JavadocPage:
    """
    The Javadoc page of one class, converted to Markdown. The summary page of a package only has a description.

    Members are keyed by the id the javadoc tool gives them: ``name(erased.Type,other.Type[])``, with ``<init>`` as the
    name of constructors.
    """

    def __init__(self, html: bytes, path: str, javadocUrls: Optional[Dict[str, str]] = None):
        self.path = path
        self._javadocUrls = javadocUrls or {}
        self._converter = JavadocConverter(self.resolveLink)
        self.description = ''
        self.fields = {}  # type: Dict[str, str]
        self.members = {}  # type: Dict[str, MemberDoc]

        soup = BeautifulSoup(html, 'lxml')
        description = soup.select_one('section.class-description, section.package-description')
        if description is not None:
            self.description = self._doc(description)
        for kindSection in soup.select("section.details section[id$='-detail']"):
            isField = kindSection['id'] in ('field-detail', 'enum-constant-detail')
            for section in kindSection.select('section.detail'):
                ident = section.get('id', '')
                if isField:
                    self.fields[ident] = self._doc(section)
                    continue
                names = []  # type: List[str]
                params = section.select_one('div.member-signature span.parameters')
                if params is not None:
                    text = params.get_text().replace('\xa0', ' ').strip()[1:-1]
                    names = [p.split()[-1] for p in splitTopLevel(text)]
                self.members[ident] = MemberDoc(self._doc(section), names)

    def resolveLink(self, href: str) -> Optional[str]:
        """ Absolute URL for a link of the page, None if the Javadoc of the target is not published anywhere known. """
        if re.match(r'[a-z]+:', href):
            return href
        path, _, fragment = href.partition('#')
        target = posixpath.normpath(posixpath.join(posixpath.dirname(self.path), path)) if path else self.path
        package = posixpath.dirname(target).replace('/', '.')
        prefixes = [p for p in self._javadocUrls if package == p or package.startswith(p + '.')]
        if target.startswith('..') or not prefixes:
            return None
        url = self._javadocUrls[max(prefixes, key=len)].rstrip('/') + '/' + target
        return url + ('#' + quote(unquote(fragment), safe='(),.') if fragment else '')

    def _doc(self, section: Tag) -> str:
        """ Description and notes found directly inside a class or member section. """
        out = []  # type: List[str]
        for child in section.find_all(['div', 'dl'], recursive=False):
            classes = child.get('class', [])
            if child.name == 'dl' and 'notes' in classes:
                # the lists placed before a class signature (all known subclasses...) can be huge: left out
                if child.find_next_sibling('div', class_='type-signature') is None:
                    out.extend(self._notes(child))
            elif 'deprecation-block' in classes:
                label = child.find('span', class_='deprecated-label')
                if label is not None:
                    label.extract()
                comment = self._converter.markdown(child)
                out.append('Deprecated:\n' + indent(comment) if comment else 'Deprecated.')
            elif 'block' in classes and child.find('span', class_='description-from-type-label') is None:
                out.extend(self._converter.blocks(child))
        return '\n\n'.join(out)

    def _notes(self, dl: Tag) -> List[str]:
        """ A ``dl.notes`` block (Parameters, Returns, Throws, See Also, Since...) as Google style sections. """
        out = []  # type: List[str]
        label = None  # type: Optional[str]
        entries = []  # type: List[str]

        def flush():
            if label is not None and entries and label not in SKIPPED_SECTIONS:
                out.append(SECTION_TITLES.get(label, label) + ':\n' + '\n'.join(indent(e) for e in entries))

        for child in dl.find_all(['dt', 'dd'], recursive=False):
            if child.name == 'dt':
                flush()
                label, entries = child.get_text().replace('\xa0', ' ').strip().rstrip(':'), []
                continue
            listed = child.select('ul.tag-list > li, ul.tag-list-long > li')
            for item in listed or [child]:
                if item.find('a', href=re.compile('serialized-form')):
                    continue
                text = '\n\n'.join(self._converter.blocks(item))
                if not text:
                    continue
                if label in NAMED_SECTIONS:
                    text = self._namedEntry(item, text)
                elif listed or label == 'See Also':
                    text = '- ' + text
                # continuation lines of an entry are indented below it
                entries.append(text.replace('\n', '\n    '))
        flush()
        return out

    @staticmethod
    def _namedEntry(item: Tag, text: str) -> str:
        """ ``name: description`` for an entry written ``<code>name</code> - description`` in the Javadoc. """
        first = item.find('code')
        match = re.match(r'(\[?`[^`]+`(?:\]\([^)]*\))?(?:`[^`]*`)?)(?: - |$)', text)
        if first is None or match is None:
            return text
        name = re.sub(r'\s+', ' ', first.get_text().replace('\xa0', ' ')).strip()
        description = text[match.end():].strip()
        return f'{name}: {description}' if description else name


def docstringSafe(doc: str) -> str:
    """ Make a text usable between triple double quotes: the backslashes of Markdown escapes must be doubled. """
    return doc.replace('\\', '\\\\').replace('"""', '\\"\\"\\"')


class MarkdownJavadoc:
    """
    Gives the Markdown documentation of Java classes, from the Javadoc HTML pages found on the classpath (the content of
    the ``-javadoc.jar`` artifacts).

    :param javadocUrls: URL where the Javadoc of a package prefix is published, for example
        ``{'org.orekit': 'https://www.orekit.org/site-orekit-14.0/apidocs/'}``. Links to classes of these packages are
        written as Markdown links, links to other classes keep only their text.
    """

    def __init__(self, javadocUrls: Optional[Dict[str, str]] = None):
        self._javadocUrls = javadocUrls or {}
        self._pages = {}  # type: Dict[str, Optional[JavadocPage]]

    def page(self, javaClass: Any) -> Optional[JavadocPage]:
        """ Page of a ``java.lang.Class``, None if there is none on the classpath or if its layout is not supported. """
        name = str(javaClass.getName())
        if name not in self._pages:
            self._pages[name] = self._load(javaClass, name)
        return self._pages[name]

    def packageDescription(self, packageName: str, javaClass: Any) -> str:
        """ Description of a package, found with the class loader of one of its classes. '' if there is none. """
        page = self._load(javaClass, packageName + '.package-summary')
        return page.description if page is not None else ''

    def _load(self, javaClass: Any, name: str) -> Optional[JavadocPage]:
        loader = javaClass.getClassLoader()
        if loader is None:  # classes of the JDK
            return None
        path = name.replace('.', '/').replace('$', '.') + '.html'
        stream = loader.getResourceAsStream(path)
        if stream is None:
            return None
        try:
            html = bytes(stream.readAllBytes())
        finally:
            stream.close()
        page = JavadocPage(html, path, self._javadocUrls)
        if not page.description and not page.members and not page.fields:
            return None  # not a class page, or the layout of an old javadoc tool
        return page

    def member(self, javaClass: Any, executable: Any, isConstructor: bool) -> Optional[MemberDoc]:
        """
        Documentation of a ``java.lang.reflect`` constructor or method seen from a class. A method that the class
        inherits without overriding it is documented in the page of the class that declares it.
        """
        generic, erased = [], []
        for parameter in executable.getParameters():
            names = (javaTypeId(parameter.getParameterizedType()), javaTypeId(parameter.getType()))
            if parameter.isVarArgs():
                names = tuple(n[:-2] + '...' if n.endswith('[]') else n for n in names)
            generic.append(names[0])
            erased.append(names[1])
        name = '<init>' if isConstructor else str(executable.getName())
        # the javadoc tool erases generic types in the ids, but keeps the name of type variables: "shiftedBy(T)"
        idents = [f"{name}({','.join(types)})" for types in (generic, erased)]
        for cls in (javaClass, executable.getDeclaringClass()):
            page = self.page(cls)
            for ident in idents:
                if page is not None and ident in page.members:
                    return page.members[ident]
        return None


def javaTypeId(javaType: Any) -> str:
    """ Name of a ``java.lang.reflect.Type`` as the javadoc tool writes it in the id of a member. """
    if hasattr(javaType, 'getBounds'):  # TypeVariable
        return str(javaType.getName())
    if hasattr(javaType, 'getGenericComponentType'):  # GenericArrayType
        return javaTypeId(javaType.getGenericComponentType()) + '[]'
    if hasattr(javaType, 'getRawType'):  # ParameterizedType
        return javaTypeId(javaType.getRawType())
    return str(javaType.getCanonicalName())
