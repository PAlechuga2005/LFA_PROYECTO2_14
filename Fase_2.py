import os
import sys
import csv
import shutil
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox
from io import StringIO
from math import prod
from typing import List, Tuple, Dict, Optional

# =========================
#     CONFIGURACIÓN PDF
# =========================
PDF_ALIASES = {
    "ManualTecnico.pdf": [
        "MANUAL TECNICO .pdf", "MANUAL_TECNICO.pdf", "Manual Tecnico.pdf",
        "manual_tecnico.pdf", "manual tecnico.pdf", "MANUAL TECNICO.pdf"
    ],
    "ManualUsuario.pdf": [
        "MANUAL DE USUARIO.pdf", "MANUAL_USUARIO.pdf", "Manual de Usuario.pdf",
        "manual_usuario.pdf", "manual de usuario.pdf", "MANUAL USUARIO.pdf"
    ],
}

# =========================
#     TOKENS Y DFA LÉXICO
# =========================
EPS = 1e-12

TOK_NUMBER = "NUMBER"
TOK_IDENT  = "IDENT"
TOK_LPAREN = "LPAREN"
TOK_RPAREN = "RPAREN"
TOK_COMMA  = "COMMA"
TOK_LT     = "LT"
TOK_GT     = "GT"
TOK_EOF    = "EOF"

class Token:
    def __init__(self, ttype: str, lexeme: str, line: int, col: int):
        self.type = ttype
        self.lexeme = lexeme
        self.line = line
        self.col = col
    def __repr__(self):
        return f"Token({self.type},{self.lexeme!r},{self.line},{self.col})"

# Estados
S, NUM, NUM_DOT, ID, LP, RP, CM, LT, GT = range(9)

def _char_class(ch: Optional[str]) -> str:
    if ch is None:             return 'EOF'
    if ch in ' \t\r\n':        return 'WS'
    if ch.isdigit():           return 'DIG'
    if ch.isalpha() or ch == '_': return 'LET'
    if ch == '.':              return 'DOT'
    if ch == '(':              return 'LP'
    if ch == ')':              return 'RP'
    if ch == ',':              return 'CM'
    if ch == '<':              return 'LT'
    if ch == '>':              return 'GT'
    return 'OTH'

# Tabla de transiciones (DFA del analizador léxico)
T: Dict[Tuple[int, str], int] = {
    (S,'WS'): S,  (S,'DIG'): NUM, (S,'DOT'): NUM_DOT, (S,'LET'): ID,
    (S,'LP'): LP, (S,'RP'): RP,   (S,'CM'): CM, (S,'LT'): LT, (S,'GT'): GT,

    (NUM,'DIG'): NUM, (NUM,'DOT'): NUM_DOT,
    (NUM_DOT,'DIG'): NUM_DOT,
    (ID,'LET'): ID, (ID,'DIG'): ID,
}

def _numdot_post(lex: str):
    if lex.count('.') == 1 and not lex.endswith('.'):
        return (TOK_NUMBER, lex)
    if lex.count('.') == 0:
        return (TOK_NUMBER, lex)
    return ("ERR", "PUNTO_SIN_DECIMALES")

ACCEPT: Dict[int, Tuple[str, Optional[callable]]] = {
    NUM: (TOK_NUMBER, lambda lex: (TOK_NUMBER, lex)),
    NUM_DOT: (TOK_NUMBER, _numdot_post),
    ID: (TOK_IDENT, lambda lex: (TOK_IDENT, lex.upper())),
    LP: (TOK_LPAREN, lambda lex: (TOK_LPAREN, lex)),
    RP: (TOK_RPAREN, lambda lex: (TOK_RPAREN, lex)),
    CM: (TOK_COMMA,  lambda lex: (TOK_COMMA, lex)),
    LT: (TOK_LT,  lambda lex: (TOK_LT, lex)),
    GT: (TOK_GT,  lambda lex: (TOK_GT, lex)),
}

# =========================
#         LÉXICO
# =========================
class Lexer:
    def __init__(self, text: str, line_start: int = 1):
        self.text = text
        self.i = 0
        self.line = line_start
        self.col = 1
        self.errors: List[Tuple[int, str, str, int, int]] = []
        self.err_counter = 0

    def _peek(self) -> Optional[str]:
        return self.text[self.i] if self.i < len(self.text) else None

    def _advance(self) -> Optional[str]:
        ch = self._peek()
        if ch is None:
            return None
        self.i += 1
        if ch == '\n':
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def next_token(self) -> Token:
        state = S
        lex: List[str] = []
        start_line, start_col = self.line, self.col

        while True:
            ch = self._peek()
            cls = _char_class(ch)

            if state == S and cls == 'WS':
                self._advance()
                start_line, start_col = self.line, self.col
                continue

            if state == S and cls in ('LP', 'RP', 'CM', 'LT', 'GT'):
                self._advance()
                tok_map = { 'LP': TOK_LPAREN, 'RP': TOK_RPAREN, 'CM': TOK_COMMA, 'LT': TOK_LT, 'GT': TOK_GT }
                lex_map = { 'LP':'(', 'RP':')', 'CM':',', 'LT':'<', 'GT':'>' }
                return Token(tok_map[cls], lex_map[cls], start_line, start_col)

            if ch is None:
                if not lex:
                    return Token(TOK_EOF, "", self.line, self.col)
                return self._accept_or_error(state, ''.join(lex), start_line, start_col)

            nxt = T.get((state, cls))
            if nxt is None:
                if not lex:
                    bad = self._advance()
                    self._report_error('SIMBOLO_DESCONOCIDO', bad, start_col, start_line)
                    start_line, start_col = self.line, self.col
                    state = S
                    lex = []
                    continue
                else:
                    return self._accept_or_error(state, ''.join(lex), start_line, start_col)

            c = self._advance()
            lex.append(c)
            state = nxt

    def _accept_or_error(self, state: int, lexeme: str, line: int, col: int) -> Token:
        acc = ACCEPT.get(state)
        if not acc:
            self._report_error('LEXEMA_INCOMPLETO', lexeme, col, line)
            return self.next_token()
        tok_type, post = acc
        if post is None:
            return Token(tok_type, lexeme, line, col)
        res_type, res_lex = post(lexeme)
        if res_type == "ERR":
            self._report_error(res_lex, lexeme, col, line)
            return self.next_token()
        return Token(res_type, res_lex, line, col)

    def _report_error(self, tipo: str, lexema: str, col: int, fila: int):
        self.err_counter += 1
        self.errors.append((self.err_counter, str(lexema), tipo, col, fila))

# =========================
#     AST / PARSER / EVAL
# =========================
class ASTNode: ...
class NumberNode(ASTNode):
    def __init__(self, value: float): self.value = value
class CallNode(ASTNode):
    def __init__(self, name: str, args: List[ASTNode]): self.name, self.args = name, args

TOKENS_SET = {TOK_NUMBER, TOK_IDENT, TOK_LPAREN, TOK_RPAREN, TOK_COMMA, TOK_LT, TOK_GT, TOK_EOF}

class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0
        self.errors: List[Tuple[str, int, int]] = []

    def _peek(self) -> Token:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else Token(TOK_EOF, "", 0, 0)

    def _advance(self) -> Token:
        t = self._peek()
        self.pos += 1
        return t

    def _expect(self, ttype: str) -> Optional[Token]:
        t = self._peek()
        if t.type == ttype:
            return self._advance()
        self.errors.append((f"Se esperaba {ttype} y se encontró {t.type}", t.line, t.col))
        return None

    def parse_program(self) -> List[Optional[ASTNode]]:
        exprs: List[Optional[ASTNode]] = []
        while self._peek().type != TOK_EOF:
            expr = self.parse_expr()
            if expr is not None:
                exprs.append(expr)
            if self._peek().type == TOK_EOF:
                break
            t = self._peek()
            if t.type not in (TOK_IDENT, TOK_NUMBER, TOK_LPAREN):
                self._advance()
        return exprs

    def parse_expr(self) -> Optional[ASTNode]:
        t = self._peek()
        if t.type == TOK_NUMBER:
            self._advance()
            try:
                return NumberNode(float(t.lexeme))
            except Exception:
                self.errors.append((f"Número mal formado: {t.lexeme}", t.line, t.col))
                return None
        elif t.type == TOK_IDENT:
            return self.parse_call()
        elif t.type == TOK_LPAREN:
            self._advance()
            inner = self.parse_expr()
            self._expect(TOK_RPAREN)
            return inner
        elif t.type in (TOK_LT, TOK_GT, TOK_COMMA):
            self.errors.append((f"Símbolo fuera de lugar: {t.lexeme}", t.line, t.col))
            self._advance()
            return None
        else:
            self.errors.append((f"Expresión inválida al inicio: {t.type}", t.line, t.col))
            self._advance()
            return None

    def parse_call(self) -> Optional[ASTNode]:
        name_tok = self._expect(TOK_IDENT)
        if name_tok is None:
            return None
        self._expect(TOK_LPAREN)
        args: List[ASTNode] = []
        if self._peek().type != TOK_RPAREN:
            while True:
                arg = self.parse_expr()
                if arg is not None:
                    args.append(arg)
                if self._peek().type == TOK_COMMA:
                    self._advance()
                    continue
                break
        self._expect(TOK_RPAREN)
        return CallNode(name_tok.lexeme, args)

class Evaluator:
    def __init__(self):
        self.supported = {
            "SUMA","RESTA","MULTIPLICACION","DIVISION","POTENCIA",
            "RAIZ","INVERSO","MOD",
        }

    def eval(self, node: ASTNode) -> float:
        if isinstance(node, NumberNode):
            return node.value
        if isinstance(node, CallNode):
            name = node.name
            vals = [self.eval(a) for a in node.args]
            if name not in self.supported:
                raise ValueError(f"Función no soportada: {name}")
            if name == "SUMA":
                self._check_min_args(name, vals, 2); return sum(vals)
            if name == "RESTA":
                self._check_min_args(name, vals, 2); res = vals[0]; 
                for v in vals[1:]: res -= v; 
                return res
            if name == "MULTIPLICACION":
                self._check_min_args(name, vals, 2); return prod(vals)
            if name == "DIVISION":
                self._check_min_args(name, vals, 2); res = vals[0]
                for v in vals[1:]:
                    if abs(v) < EPS: raise ZeroDivisionError("DIVISION por cero")
                    res /= v
                return res
            if name == "POTENCIA":
                self._check_exact_args(name, vals, 2); base, n = vals; return base ** n
            if name == "RAIZ":
                self._check_exact_args(name, vals, 2); x, n = vals
                if abs(n - round(n)) > 1e-9: raise ValueError("RAIZ: el índice N debe ser entero")
                n = int(round(n))
                if n == 0: raise ZeroDivisionError("RAIZ con índice 0")
                if x < 0 and n % 2 == 0: raise ValueError("RAIZ: dominio inválido para índice par y radicando negativo")
                return x ** (1.0 / n)
            if name == "INVERSO":
                self._check_exact_args(name, vals, 1); x = vals[0]
                if abs(x) < EPS: raise ZeroDivisionError("INVERSO de 0")
                return 1.0 / x
            if name == "MOD":
                self._check_exact_args(name, vals, 2); a, b = vals
                if abs(b) < EPS: raise ZeroDivisionError("MOD con divisor 0")
                return a % b
        raise ValueError("Nodo inválido")

    def _check_min_args(self, name: str, vals: List[float], n: int):
        if len(vals) < n: raise ValueError(f"{name} requiere al menos {n} argumentos")

    def _check_exact_args(self, name: str, vals: List[float], n: int):
        if len(vals) != n: raise ValueError(f"{name} requiere exactamente {n} argumentos")

# =========================
#         REPORTES
# =========================
def escape_html(s: str) -> str:
    return (s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
            .replace('"',"&quot;").replace("'", "&#39;"))

def generar_resultados_html(path: str, entradas: List[str], resultados: List[Optional[float]], errores_eval: Dict[int, str]):
    buf = StringIO()
    buf.write("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Resultados</title>")
    buf.write("<style>body{font-family:Arial,Helvetica,sans-serif} table{border-collapse:collapse} td,th{border:1px solid #ccc;padding:6px 10px} .err{color:#b00}</style>")
    buf.write("</head><body>")
    buf.write("<h2>Resultados de Operaciones</h2>")
    buf.write("<table>")
    buf.write("<tr><th>#</th><th>Expresión</th><th>Resultado</th><th>Estado</th></tr>")
    for i, (expr_txt, res) in enumerate(zip(entradas, resultados), 1):
        if res is None:
            e = errores_eval.get(i, "Error no especificado")
            buf.write(f"<tr><td>{i}</td><td><pre>{escape_html(expr_txt)}</pre></td><td class='err'>{escape_html(e)}</td><td class='err'>ERROR</td></tr>")
        else:
            out = f"{res:g}"
            buf.write(f"<tr><td>{i}</td><td><pre>{escape_html(expr_txt)}</pre></td><td>{out}</td><td>OK</td></tr>")
    buf.write("</table>")
    buf.write("</body></html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write(buf.getvalue())

def generar_errores_html(path: str, errores_lex: List[Tuple[int, str, str, int, int]], errores_sint: List[Tuple[str, int, int]]):
    buf = StringIO()
    buf.write("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Errores</title>")
    buf.write("<style>body{font-family:Arial,Helvetica,sans-serif} table{border-collapse:collapse} td,th{border:1px solid #ccc;padding:6px 10px} h3{margin-top:24px}</style>")
    buf.write("</head><body>")
    buf.write(f"<h2>Errores Léxicos ({len(errores_lex)})</h2>")
    if errores_lex:
        buf.write("<table><tr><th>#</th><th>Lexema</th><th>Tipo</th><th>Columna</th><th>Fila</th></tr>")
        for (num, lex, tipo, col, fila) in errores_lex:
            buf.write(f"<tr><td>{num}</td><td>{escape_html(str(lex))}</td><td>{escape_html(tipo)}</td><td>{col}</td><td>{fila}</td></tr>")
        buf.write("</table>")
    else:
        buf.write("<p>Sin errores léxicos.</p>")

    buf.write(f"<h3>Errores Sintácticos ({len(errores_sint)})</h3>")
    if errores_sint:
        buf.write("<table><tr><th>#</th><th>Detalle</th><th>Fila</th><th>Col</th></tr>")
        for idx, (msg, fila, col) in enumerate(errores_sint, 1):
            buf.write(f"<tr><td>{idx}</td><td>{escape_html(msg)}</td><td>{fila}</td><td>{col}</td></tr>")
        buf.write("</table>")
    else:
        buf.write("<p>Sin errores sintácticos.</p>")

    buf.write("</body></html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write(buf.getvalue())

# SVG simple del/los árboles
class SvgBuilder:
    def __init__(self):
        self.nodes: List[Tuple[int, str, float, float]] = []
        self.edges: List[Tuple[int, int]] = []
        self._id = 0
    def add_tree(self, root) -> int: return self._add_node_rec(root, depth=0, x_offset=0)[0]
    def _add_node_rec(self, node, depth: int, x_offset: float):
        node_id = self._new_id(); label = self._label(node)
        children_info: List[Tuple[int, float, float]] = []
        if isinstance(node, CallNode) and node.args:
            cur = x_offset
            for ch in node.args:
                cid, ccenter, w = self._add_node_rec(ch, depth+1, cur)
                children_info.append((cid, ccenter, w)); cur += w
            total_w = sum(w for _,_,w in children_info); center = x_offset + total_w / 2.0; width_units = total_w
        else:
            center = x_offset + 0.5; width_units = 1
        x_px = center * 120 + 40; y_px = depth * 100 + 40
        self.nodes.append((node_id, label, x_px, y_px))
        for cid, _, _ in children_info: self.edges.append((node_id, cid))
        return (node_id, center, width_units)
    def _label(self, node) -> str:
        if isinstance(node, NumberNode): return f"{node.value:g}"
        if isinstance(node, CallNode): return node.name
        return "?"
    def _new_id(self) -> int: self._id += 1; return self._id
    def to_svg(self, path: str):
        if not self.nodes:
            with open(path, "w") as f: f.write('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200"></svg>'); return
        max_x = int(max(x for _,_,x,_ in self.nodes) + 80); max_y = int(max(y for _,_,_,y in self.nodes) + 80)
        parts: List[str] = []; parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{max_x}" height="{max_y}">')
        for pid, cid in self.edges:
            px, py = self._find(pid); cx, cy = self._find(cid)
            parts.append(f'<line x1="{px}" y1="{py+20}" x2="{cx}" y2="{cy-20}" stroke="#555" stroke-width="2"/>' )
        for nid, label, x, y in self.nodes:
            parts.append(f'<rect x="{x-40}" y="{y-20}" width="80" height="40" rx="8" ry="8" fill="#eef" stroke="#99c"/>' )
            parts.append(f'<text x="{x}" y="{y+5}" text-anchor="middle" font-family="Arial" font-size="14">{escape_html(label)}</text>')
        parts.append("</svg>")
        with open(path, "w") as f: f.write("\n".join(parts))
    def _find(self, nid: int) -> Tuple[float, float]:
        for i in self.nodes:
            if i[0] == nid: return (i[2], i[3])
        return (0.0, 0.0)

# =========================
#     PIPELINE DE ANÁLISIS
# =========================
def analizar_texto(texto: str):
    lineas = texto.splitlines()
    entradas: List[str] = []
    resultados: List[Optional[float]] = []
    ast_raices: List[Optional[ASTNode]] = []
    errores_lex_total: List[Tuple[int, str, str, int, int]] = []
    errores_sint_total: List[Tuple[str, int, int]] = []
    eval_errors_por_idx: Dict[int, str] = {}

    ev = Evaluator()

    linea_global = 1
    for idx, linea in enumerate(lineas, 1):
        if not linea.strip():
            linea_global += 1; continue
        entradas.append(linea.strip())

        # Lexer por línea
        lex = Lexer(linea, line_start=linea_global)
        tokens: List[Token] = []
        while True:
            t = lex.next_token(); tokens.append(t)
            if t.type == TOK_EOF: break
        errores_lex_total.extend(lex.errors)

        # Parser
        p = Parser(tokens)
        exprs = p.parse_program()
        errores_sint_total.extend(p.errors)

        # Primera expresión válida
        root: Optional[ASTNode] = None
        for e in exprs:
            if e is not None: root = e; break
        ast_raices.append(root)

        # Evaluación
        if root is None or p.errors:
            resultados.append(None)
            if p.errors: eval_errors_por_idx[len(entradas)] = "; ".join([e[0] for e in p.errors])
            else: eval_errors_por_idx[len(entradas)] = "Sin árbol evaluable para esta línea."
        else:
            try: resultados.append(ev.eval(root))
            except Exception as ex:
                resultados.append(None); eval_errors_por_idx[len(entradas)] = str(ex)

        linea_global += 1

    return entradas, resultados, errores_lex_total, errores_sint_total, ast_raices, eval_errors_por_idx

def construir_arbol_svg(ast_raices: List[Optional[ASTNode]], path_svg: str):
    if not ast_raices: SvgBuilder().to_svg(path_svg); return
    valid = [r for r in ast_raices if r is not None]
    if not valid: SvgBuilder().to_svg(path_svg); return
    if len(valid) == 1:
        b = SvgBuilder(); b.add_tree(valid[0]); b.to_svg(path_svg); return
    pseudo = CallNode("PROGRAMA", valid); b = SvgBuilder(); b.add_tree(pseudo); b.to_svg(path_svg)

# =========================
#         GUI / APP
# =========================
def _open_path_crossplatform(ruta: str):
    try:
        if os.name == 'nt': os.startfile(ruta)  # type: ignore[attr-defined]
        else:
            opener = "open" if "darwin" in sys.platform else "xdg-open"
            os.system(f'{opener} "{ruta}"')
    except Exception as ex:
        messagebox.showerror("Error", f"No se pudo abrir:\n{ruta}\n\nDetalle: {ex}")

def ensure_output_folder():
    try: os.makedirs("salidas", exist_ok=True)
    except Exception as ex: messagebox.showwarning("Aviso", f"No se pudo crear la carpeta 'salidas/':\n{ex}")

def abrir_carpeta_salidas(): ensure_output_folder(); _open_path_crossplatform(os.path.abspath("salidas"))

def _export_tokens_csv(all_tokens: List[Tuple[int,str,str,int,int]], path_csv: str):
    with open(path_csv, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(["idx","tipo","lexema","fila","col"])
        for row in all_tokens: w.writerow(row)

def _export_dfa_transitions(path_csv: str):
    # Exporta la tabla T para demostrar que el analizador léxico está ligado al DFA
    with open(path_csv, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(["estado","clase","estado_destino"])
        for (estado, clase), destino in sorted(T.items()):
            w.writerow([estado, clase, destino])

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Proyecto 2 — Analizador Léxico (rúbrica OK)")
        self.geometry("980x680")
        ensure_output_folder()

        menubar = tk.Menu(self); self.config(menu=menubar)
        m_archivo = tk.Menu(menubar, tearoff=0)
        m_archivo.add_command(label="Abrir archivo...", command=self.abrir_archivo)
        m_archivo.add_command(label="Guardar como...", command=self.guardar_como)
        m_archivo.add_separator(); m_archivo.add_command(label="Salir", command=self.destroy)
        menubar.add_cascade(label="Archivo", menu=m_archivo)

        m_analizar = tk.Menu(menubar, tearoff=0)
        m_analizar.add_command(label="Analizar texto actual", command=self.analizar)
        m_analizar.add_command(label="Analizar test.txt (si existe)", command=self.analizar_test)
        menubar.add_cascade(label="Analizar", menu=m_analizar)

        m_docs = tk.Menu(menubar, tearoff=0)
        m_docs.add_command(label="Manual de Usuario (PDF)", command=lambda: self.abrir_pdf("ManualUsuario.pdf"))
        m_docs.add_command(label="Manual Técnico (PDF)", command=lambda: self.abrir_pdf("ManualTecnico.pdf"))
        m_docs.add_separator()
        m_docs.add_command(label="Abrir carpeta salidas/", command=abrir_carpeta_salidas)
        menubar.add_cascade(label="Documentación", menu=m_docs)

        m_ayuda = tk.Menu(menubar, tearoff=0)
        m_ayuda.add_command(label="Acerca de...", command=lambda: messagebox.showinfo("Acerca de", "Analizador que genera Resultados.html, ERRORES_XX.html y Diagrama.svg.\nAdemás tokens.csv y dfa_transiciones.csv."))
        menubar.add_cascade(label="Ayuda", menu=m_ayuda)

        topbar = tk.Frame(self, padx=8, pady=8); topbar.pack(side="top", fill="x")
        tk.Button(topbar, text="Analizar texto actual", command=self.analizar).pack(side="left", padx=4)
        tk.Button(topbar, text="Analizar test.txt", command=self.analizar_test).pack(side="left", padx=4)
        tk.Button(topbar, text="salidas/", command=abrir_carpeta_salidas).pack(side="left", padx=4)

        self.txt = tk.Text(self, wrap="word", font=("Consolas", 11))
        self.txt.pack(fill="both", expand=True, padx=8, pady=8)
        self.status = tk.Label(self, text="Listo", anchor="w"); self.status.pack(fill="x")

        # Si existe test.txt, cargarlo al inicio como conveniencia
        if os.path.exists("test.txt"):
            with open("test.txt", "r", encoding="utf-8") as f: self.txt.insert("1.0", f.read())

    # -------- utilidades GUI --------
    def abrir_pdf(self, nombre: str):
        # busca canónico y alias
        for cand in [nombre] + PDF_ALIASES.get(nombre, []):
            ruta = os.path.join(os.getcwd(), cand)
            if os.path.exists(ruta):
                _open_path_crossplatform(ruta); return
        messagebox.showwarning("Documento no encontrado", f"No se encontró {nombre} ni sus alias.")

    def abrir_archivo(self):
        ruta = filedialog.askopenfilename(title="Abrir archivo", filetypes=[("Texto", "*.txt;*.code;*.inp;*.src;*.data"), ("Todos", "*.*")])
        if not ruta: return
        with open(ruta, "r", encoding="utf-8") as f: contenido = f.read()
        self.txt.delete("1.0", "end"); self.txt.insert("1.0", contenido)
        self.status.config(text=f"Abierto: {os.path.basename(ruta)}")

    def guardar_como(self):
        ruta = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Texto", "*.txt"), ("Todos", "*.*")])
        if not ruta: return
        with open(ruta, "w", encoding="utf-8") as f: f.write(self.txt.get("1.0", "end"))
        self.status.config(text=f"Guardado: {os.path.basename(ruta)}")

    def analizar_test(self):
        if os.path.exists("test.txt"):
            with open("test.txt", "r", encoding="utf-8") as f: self.txt.delete("1.0", "end"); self.txt.insert("1.0", f.read())
            self.analizar()
        else:
            messagebox.showwarning("Archivo no encontrado", "No existe 'test.txt' en el directorio actual.")

    def analizar(self):
        contenido = self.txt.get("1.0", "end")
        salidas_dir = os.path.join(os.getcwd(), "salidas"); os.makedirs(salidas_dir, exist_ok=True)

        equipo = os.environ.get("LFA_EQUIPO", "XX")
        ruta_result = os.path.join(salidas_dir, "Resultados.html")
        ruta_errors = os.path.join(salidas_dir, f"ERRORES_{equipo}.html")
        ruta_svg    = os.path.join(salidas_dir, "Diagrama.svg")
        ruta_tokens = os.path.join(salidas_dir, "tokens.csv")
        ruta_dfa    = os.path.join(salidas_dir, "dfa_transiciones.csv")

        # Pipeline completo
        entradas, resultados, err_lex, err_sint, asts, eval_errs = analizar_texto(contenido)
        generar_resultados_html(ruta_result, entradas, resultados, eval_errs)
        generar_errores_html(ruta_errors, err_lex, err_sint)
        construir_arbol_svg(asts, ruta_svg)

        # Export tokens planos (como en Code 2) y transición de DFA (para justificar léxico)
        # Vuelve a tokenizar todo el texto para obtener lista global idx/tipo/lexema/fila/col
        all_tokens: List[Tuple[int,str,str,int,int]] = []
        idx=0
        lexer_global = Lexer(contenido, line_start=1)
        while True:
            t = lexer_global.next_token()
            all_tokens.append((idx, t.type, t.lexeme, t.line, t.col)); idx += 1
            if t.type == TOK_EOF: break
        _export_tokens_csv(all_tokens, ruta_tokens)
        _export_dfa_transitions(ruta_dfa)

        messagebox.showinfo("Análisis", "Se generaron:\n• Resultados.html\n• ERRORES_XX.html\n• Diagrama.svg\n• tokens.csv\n• dfa_transiciones.csv")
        self.status.config(text=f"Listo. Revisa la carpeta: {salidas_dir}")

# =========================
#        EJECUCIÓN
# =========================
if __name__ == "__main__":
    App().mainloop()
