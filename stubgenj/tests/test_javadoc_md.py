import pytest

pytest.importorskip('bs4')
pytest.importorskip('lxml')

from stubgenj._javadoc_md import JavadocPage, MarkdownJavadoc, docstringSafe  # noqa: E402

# Trimmed down page with the layout of the javadoc tool of JDK 21
PAGE = b'''<!DOCTYPE HTML>
<html><body><main role="main">
<section class="class-description" id="class-description">
<dl class="notes"><dt>All Known Implementing Classes:</dt><dd><code><a href="Impl.html">Impl</a></code></dd></dl>
<hr>
<div class="type-signature"><span class="modifiers">public class </span>Date</div>
<div class="block">An instant in a <a href="TimeScale.html"><code>time scale</code></a>, see
 <a href="../../other/Thing.html#get()"><code>Thing.get()</code></a> and List&lt;T&gt;.
 <p>Example:
 <pre>
   Date d = new Date();
   d.shiftedBy(1.0);
 </pre>
 <ul>
   <li>first<li><p>second</p><p>with details</p>
 </ul></div>
<dl class="notes"><dt>See Also:</dt><dd><ul class="tag-list">
<li><a href="TimeScale.html"><code>TimeScale</code></a></li>
<li><a href="../../../serialized-form.html#org.demo.time.Date">Serialized Form</a></li>
</ul></dd><dt>Author:</dt><dd>Somebody</dd></dl>
</section>
<section class="details">
<ul><li><section class="field-details" id="field-detail"><ul><li>
<section class="detail" id="EPOCH"><h3>EPOCH</h3>
<div class="member-signature">public static final Date EPOCH</div>
<div class="block">Reference epoch, a \\d+ pattern.</div>
</section></li></ul></section></li>
<li><section class="constructor-details" id="constructor-detail"><ul><li>
<section class="detail" id="&lt;init&gt;(int,int)"><h3>Date</h3>
<div class="member-signature"><span class="element-name">Date</span><wbr><span class="parameters">(int&nbsp;year,
 int&nbsp;dayNumber)</span></div>
<div class="block">Build a date.</div>
<dl class="notes"><dt>Parameters:</dt><dd><code>year</code> - year number</dd>
<dd><code>dayNumber</code> - day in the year</dd>
<dt>Throws:</dt><dd><code><a href="https://example.org/IAE.html">IllegalArgumentException</a></code> - if out of
 range</dd></dl>
</section></li></ul></section></li>
<li><section class="method-details" id="method-detail"><ul>
<li><section class="detail" id="shiftedBy(double)"><h3>shiftedBy</h3>
<div class="member-signature"><span class="element-name">shiftedBy</span>
<span class="parameters">(double&nbsp;dt)</span></div>
<div class="block"><span class="description-from-type-label">Description copied from interface: Shiftable</span></div>
<div class="block">Shift by seconds.</div>
<dl class="notes"><dt>Specified by:</dt><dd><code>shiftedBy</code> in interface <code>Shiftable</code></dd>
<dt>Parameters:</dt><dd><code>dt</code> - shift in seconds</dd>
<dt>Returns:</dt><dd>shifted instance</dd><dt>Since:</dt><dd>12.0</dd></dl>
</section></li>
<li><section class="detail" id="shiftedBy(T[])"><h3>shiftedBy</h3>
<div class="member-signature"><span class="element-name">shiftedBy</span>
<span class="parameters">(T[]&nbsp;field)</span></div><div class="block">Shift by field values.</div>
</section></li>
<li><section class="detail" id="shiftedBy(java.util.Map,double...)"><h3>shiftedBy</h3>
<div class="member-signature"><span class="element-name">shiftedBy</span><span class="parameters">(Map&lt;String,<wbr>
 Double&gt;&nbsp;shifts, double...&nbsp;others)</span></div>
<div class="deprecation-block"><span class="deprecated-label">Deprecated.</span>
<div class="deprecation-comment">use the other one</div></div>
<div class="block">Shift by many.</div>
</section></li>
</ul></section></li></ul>
</section>
</main></body></html>'''

URLS = {'org.demo': 'https://demo.org/apidocs'}


def test_class_description():
    page = JavadocPage(PAGE, 'org/demo/time/Date.html', URLS)
    assert page.description == '''\
An instant in a [`time scale`](https://demo.org/apidocs/org/demo/time/TimeScale.html), see `Thing.get()` and List\\<T>.

Example:

```java
Date d = new Date();
d.shiftedBy(1.0);
```

- first

- second

    with details

See also:
    - [`TimeScale`](https://demo.org/apidocs/org/demo/time/TimeScale.html)'''


def test_links_without_known_url_keep_their_text():
    page = JavadocPage(PAGE, 'org/demo/time/Date.html')
    assert page.description.startswith('An instant in a `time scale`, see `Thing.get()`')


def test_fields():
    page = JavadocPage(PAGE, 'org/demo/time/Date.html', URLS)
    assert page.fields == {'EPOCH': 'Reference epoch, a \\\\d+ pattern.'}
    assert docstringSafe(page.fields['EPOCH']) == 'Reference epoch, a \\\\\\\\d+ pattern.'


def test_members_are_keyed_by_erased_signature():
    page = JavadocPage(PAGE, 'org/demo/time/Date.html', URLS)
    assert set(page.members) == {'<init>(int,int)', 'shiftedBy(double)', 'shiftedBy(T[])',
                                 'shiftedBy(java.util.Map,double...)'}

    ctor = page.members['<init>(int,int)']
    assert ctor.paramNames == ['year', 'dayNumber']
    assert ctor.doc == '''\
Build a date.

Parameters:
    year: year number
    dayNumber: day in the year

Raises:
    IllegalArgumentException: if out of range'''

    shifted = page.members['shiftedBy(double)']
    assert shifted.paramNames == ['dt']
    assert shifted.doc == '''\
Shift by seconds.

Parameters:
    dt: shift in seconds

Returns:
    shifted instance

Since:
    12.0'''

    many = page.members['shiftedBy(java.util.Map,double...)']
    assert many.paramNames == ['shifts', 'others']
    assert many.doc == 'Deprecated:\n    use the other one\n\nShift by many.'


PACKAGE_PAGE = b'''<html><body><main role="main">
<section class="package-description" id="package-description">
<div class="block">Dates and <a href="Date.html"><code>instants</code></a>.
 <img src="doc-files/diagram.png" alt="class diagram"></div>
</section></main></body></html>'''


class _Stream:
    def __init__(self, content):
        self._content = content

    def readAllBytes(self):
        return self._content

    def close(self):
        pass


class _Loader:
    PAGES = {'org/demo/time/Date.html': PAGE, 'org/demo/time/package-summary.html': PACKAGE_PAGE}

    def getResourceAsStream(self, path):
        return _Stream(self.PAGES[path]) if path in self.PAGES else None


class _Class:
    def __init__(self, name, canonicalName=None, loader=None):
        self._name, self._canonicalName, self._loader = name, canonicalName or name, loader

    def getName(self):
        return self._name

    def getCanonicalName(self):
        return self._canonicalName

    def getClassLoader(self):
        return self._loader


class _TypeVariable:
    def getName(self):
        return 'T'

    def getBounds(self):
        return []


class _GenericArray:
    def getGenericComponentType(self):
        return _TypeVariable()


class _Parameter:
    def __init__(self, cls, varArgs=False, genericType=None):
        self._cls, self._varArgs, self._genericType = cls, varArgs, genericType or cls

    def getType(self):
        return self._cls

    def getParameterizedType(self):
        return self._genericType

    def isVarArgs(self):
        return self._varArgs


class _Executable:
    def __init__(self, name, declaringClass, parameters):
        self._name, self._declaringClass, self._parameters = name, declaringClass, parameters

    def getName(self):
        return self._name

    def getDeclaringClass(self):
        return self._declaringClass

    def getParameters(self):
        return self._parameters


def test_member_lookup_from_reflection():
    date = _Class('org.demo.time.Date', loader=_Loader())
    subclass = _Class('org.demo.time.Date$Sub', 'org.demo.time.Date.Sub', loader=_Loader())
    jdkClass = _Class('java.lang.Object')
    javadoc = MarkdownJavadoc(URLS)

    assert javadoc.page(jdkClass) is None
    assert javadoc.page(subclass) is None
    assert javadoc.page(date) is javadoc.page(date)

    ctor = _Executable('org.demo.time.Date', date, [_Parameter(_Class('int')), _Parameter(_Class('int'))])
    assert javadoc.member(date, ctor, True).paramNames == ['year', 'dayNumber']

    varArgs = _Executable('shiftedBy', date, [_Parameter(_Class('java.util.Map')),
                                              _Parameter(_Class('[D', 'double[]'), varArgs=True)])
    assert javadoc.member(date, varArgs, False).paramNames == ['shifts', 'others']

    # type variables keep their name in the ids of the javadoc tool, where reflection gives the erased bound
    generic = _Executable('shiftedBy', date, [_Parameter(_Class('[Ljava.lang.Number;', 'java.lang.Number[]'),
                                                         genericType=_GenericArray())])
    assert javadoc.member(date, generic, False).doc == 'Shift by field values.'

    # a method inherited without being overridden is documented in the page of its declaring class
    inherited = _Executable('shiftedBy', date, [_Parameter(_Class('double'))])
    assert javadoc.member(subclass, inherited, False).doc.startswith('Shift by seconds.')

    unknown = _Executable('missing', date, [])
    assert javadoc.member(date, unknown, False) is None


def test_package_description():
    javadoc = MarkdownJavadoc(URLS)
    date = _Class('org.demo.time.Date', loader=_Loader())
    assert javadoc.packageDescription('org.demo.time', date) == (
        'Dates and [`instants`](https://demo.org/apidocs/org/demo/time/Date.html). '
        '![class diagram](https://demo.org/apidocs/org/demo/time/doc-files/diagram.png)')
    assert javadoc.packageDescription('org.demo.other', date) == ''
