"""Validate actual message content before branding can hide an empty email."""
import re
from html import escape, unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style', 'head', 'template'}:
            self.ignored += 1

    def handle_endtag(self, tag):
        if tag in {'script', 'style', 'head', 'template'} and self.ignored:
            self.ignored -= 1

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def message_body(html):
    if not isinstance(html, str):
        return ''
    if '<!--solvit-wrapped-->' not in html:
        return html
    # New retries carry explicit body boundaries; support previously queued wrappers too.
    match = re.search(r'<!--solvit-body-start-->(.*?)<!--solvit-body-end-->', html, re.S)
    if not match:
        match = re.search(r'<tr><td style="padding:18px 32px 28px 32px;[^"]*">(.*?)</td>\s*</tr>', html, re.S)
    return match.group(1) if match else ''


def meaningful(value, html=False):
    if not isinstance(value, str):
        return False
    if html:
        parser = _VisibleText()
        parser.feed(message_body(value))
        value = ' '.join(parser.parts)
    value = re.sub(r'\{\{.*?\}\}', '', unescape(value), flags=re.S)
    value = re.sub(r'[\s\u200b-\u200f\ufeff]+', ' ', value).strip()
    return bool(value) and value.casefold() not in {'(no body)', 'no body', '(no content)', 'no content', 'undefined', 'null', 'none'}


def content_error(subject, html):
    if not meaningful(subject) or any(char in subject for char in '\r\n'):
        return 'Email subject is empty or invalid'
    if not meaningful(html, html=True):
        return 'Email message body is empty or invalid'
    return None


# Shared email action buttons retain their original destinations.

BUTTON_STYLE = 'display:inline-block;background-color:#df1834;color:#ffffff;text-decoration:none;border:12px solid #df1834;border-left-width:20px;border-right-width:20px;border-radius:7px;font-family:Arial,sans-serif;font-size:15px;font-weight:bold;line-height:20px;text-align:center;'


def secure_web_link(value):
    try:
        parts = urlsplit(value)
        return parts.scheme == 'https' and bool(parts.hostname) and not parts.username and not parts.password and not any(ord(char)<33 for char in value)
    except (ValueError, TypeError):
        return False


def action_button(link, label):
    if not secure_web_link(link):
        raise ValueError('Email action requires a valid HTTPS destination')
    return '<p><a data-solvit-action="button" href="'+escape(link,quote=True)+'" style="'+BUTTON_STYLE+'">'+escape(label)+'</a></p>'


class ButtonRenderer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts=[]

    def handle_starttag(self, tag, attrs):
        values=dict(attrs)
        if tag=='a' and secure_web_link(values.get('href')) and values.get('data-solvit-action')!='button':
            attrs=[(key,value) for key,value in attrs if key not in {'style','data-solvit-action'}]
            attrs.extend([('data-solvit-action','button'),('style',(values.get('style') or '')+';'+BUTTON_STYLE)])
            self.parts.append('<a'+''.join(' '+key+'="'+escape(value or '',quote=True)+'"' for key,value in attrs)+'>')
        else:
            self.parts.append(self.get_starttag_text())

    def handle_startendtag(self, tag, attrs):self.parts.append(self.get_starttag_text())
    def handle_endtag(self, tag):self.parts.append('</'+tag+'>')
    def handle_data(self, data):self.parts.append(data)
    def handle_entityref(self, name):self.parts.append('&'+name+';')
    def handle_charref(self, name):self.parts.append('&#'+name+';')
    def handle_comment(self, data):self.parts.append('<!--'+data+'-->')
    def handle_decl(self, decl):self.parts.append('<!'+decl+'>')


def style_action_links(body):
    renderer=ButtonRenderer();renderer.feed(body);renderer.close()
    return ''.join(renderer.parts)


def action_label(link):
    path=urlsplit(link).path
    if path=='/reset-password':return 'Reset password'
    if path=='/login':return 'Sign in to Solvit People'
    if path in {'/solver-assessments','/solver-apply'}:return 'Open assessment'
    if path=='/performance':return 'Open review'
    if path=='/leave':return 'View leave request'
    if path=='/my-tasks':return 'Open assigned task'
    if path=='/policies':return 'Read policy'
    if path in {'/lnd','/learning'}:return 'View training'
    if path=='/benefits':return 'View benefits request'
    if path=='/forms':return 'Open form'
    return 'Open in Solvit People'


class TemplateActions(ButtonRenderer):
    """Convert action placeholders in body text, without nesting existing links."""
    def __init__(self, context):
        super().__init__()
        self.context=context
        self.anchors=0
        self.ignored=0

    def handle_starttag(self, tag, attrs):
        if tag=='a':self.anchors+=1
        if tag in {'script','style','head','template'}:self.ignored+=1
        super().handle_starttag(tag,attrs)

    def handle_endtag(self, tag):
        if tag=='a':self.anchors=max(0,self.anchors-1)
        if tag in {'script','style','head','template'}:self.ignored=max(0,self.ignored-1)
        super().handle_endtag(tag)

    def handle_data(self, data):
        def replace(match):
            key=match.group(1)
            value=self.context.get(key)
            if self.ignored or key not in {'platform_link','login_url','reset_link','test_link','link'} or not isinstance(value,str) or not secure_web_link(value):return match.group(0)
            label={'login_url':'Sign in to Solvit People','reset_link':'Reset password','test_link':'Open assessment'}.get(key,action_label(value))
            return escape(label) if self.anchors else action_button(value,label)[3:-4]
        self.parts.append(re.sub(r'\{\{\s*(\w+)\s*\}\}',replace,data))


def prepare_action_template(body, context):
    parser=TemplateActions(context);parser.feed(body);parser.close()
    return ''.join(parser.parts)
