import tkinter as tk
from tkinter import filedialog, messagebox
import os
import sys
from math import prod
from io import StringIO
from typing import List, Tuple, Dict, Optional


EPS = 1e-12

# Tokens
TOK_NUMBER = "NUMBER"
TOK_IDENT  = "IDENT"
TOK_LPAREN = "LPAREN"
TOK_RPAREN = "RPAREN"
TOK_COMMA  = "COMMA"
TOK_EOF    = "EOF"


class Token:
    def __init__(self, ttype: str, lexeme: str, line: int, col: int):
        self.type = ttype
        self.lexeme = lexeme
        self.line = line
        self.col = col
    def __repr__(self):
        return f"Token({self.type},{self.lexeme!r},{self.line},{self.col})"


S, NUM, NUM_DOT, ID, LP, RP, CM = range(7)


def _char_class(ch: Optional[str]) -> str:
    if ch is None:     return 'EOF'
    if ch in ' \t\r\n':return 'WS'
    if ch.isdigit():   return 'DIG'
    if ch.isalpha() or ch == '_': return 'LET'
    if ch == '.':      return 'DOT'
    if ch == '(':      return 'LP'
    if ch == ')':      return 'RP'
    if ch == ',':      return 'CM'
    return 'OTH'

# Tabla de transiciones del DFA
T: Dict[Tuple[int, str], int] = {
    (S,'WS'): S,  (S,'DIG'): NUM, (S,'DOT'): NUM_DOT, (S,'LET'): ID,
    (S,'LP'): LP, (S,'RP'): RP,   (S,'CM'): CM,

    (NUM,'DIG'): NUM, (NUM,'DOT'): NUM_DOT,

    (NUM_DOT,'DIG'): NUM_DOT,

    (ID,'LET'): ID, (ID,'DIG'): ID,
}

# Estados de aceptación

def _numdot_post(lex: str):
    # NUMBER válido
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
}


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

            # Estado inicial
            if state == S and cls == 'WS':
                self._advance()
                start_line, start_col = self.line, self.col
                continue

            # Símbolos simples en S
            if state == S and cls in ('LP', 'RP', 'CM'):
                self._advance()
                tok_type = { 'LP': TOK_LPAREN, 'RP': TOK_RPAREN, 'CM': TOK_COMMA }[cls]
                return Token(tok_type, {'LP':'(', 'RP':')', 'CM':','}[cls], start_line, start_col)

            # EOF
            if ch is None:
                if not lex:
                    return Token(TOK_EOF, "", self.line, self.col)
                return self._accept_or_error(state, ''.join(lex), start_line, start_col)

            # Transición
            nxt = T.get((state, cls))
            if nxt is None:
                # Aceptar lo acumulado
                if not lex:
                    # Carácter desconocido desde estado S
                    bad = self._advance()
                    self._report_error('SIMBOLO_DESCONOCIDO', bad, start_col, start_line)
                    start_line, start_col = self.line, self.col
                    state = S
                    lex = []
                    continue
                else:
                    return self._accept_or_error(state, ''.join(lex), start_line, start_col)

            # Consumir y continuar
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


class ASTNode: ...

class NumberNode(ASTNode):
    def __init__(self, value: float):
        self.value = value

class CallNode(ASTNode):
    def __init__(self, name: str, args: List[ASTNode]):
        self.name = name
        self.args = args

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
                val = float(t.lexeme)
            except Exception:
                val = 0.0
            return NumberNode(val)
        elif t.type == TOK_IDENT:
            return self.parse_call()
        elif t.type == TOK_LPAREN:
            self._advance()
            inner = self.parse_expr()
            self._expect(TOK_RPAREN)
            return inner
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
            "SUMA",
            "RESTA",
            "MULTIPLICACION",
            "DIVISION",
            "POTENCIA",
            "RAIZ",
            "INVERSO",
            "MOD",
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
                self._check_min_args(name, vals, 2)
                return sum(vals)
            if name == "RESTA":
                self._check_min_args(name, vals, 2)
                res = vals[0]
                for v in vals[1:]:
                    res -= v
                return res
            if name == "MULTIPLICACION":
                self._check_min_args(name, vals, 2)
                return prod(vals)
            if name == "DIVISION":
                self._check_min_args(name, vals, 2)
                res = vals[0]
                for v in vals[1:]:
                    if abs(v) < EPS:
                        raise ZeroDivisionError("DIVISION por cero")
                    res /= v
                return res
            if name == "POTENCIA":
                self._check_exact_args(name, vals, 2)
                base, n = vals
                return base ** n
            if name == "RAIZ":
                self._check_exact_args(name, vals, 2)
                x, n = vals
                if abs(n - round(n)) > 1e-9:
                    raise ValueError("RAIZ: el índice N debe ser entero")
                n = int(round(n))
                if n == 0:
                    raise ZeroDivisionError("RAIZ con índice 0")
                if x < 0 and n % 2 == 0:
                    raise ValueError("RAIZ: dominio inválido para índice par y radicando negativo")
                return x ** (1.0 / n)
            if name == "INVERSO":
                self._check_exact_args(name, vals, 1)
                x = vals[0]
                if abs(x) < EPS:
                    raise ZeroDivisionError("INVERSO de 0")
                return 1.0 / x
            if name == "MOD":
                self._check_exact_args(name, vals, 2)
                a, b = vals
                if abs(b) < EPS:
                    raise ZeroDivisionError("MOD con divisor 0")
                return a % b
        raise ValueError("Nodo inválido")

    def _check_min_args(self, name: str, vals: List[float], n: int):
        if len(vals) < n:
            raise ValueError(f"{name} requiere al menos {n} argumentos")

    def _check_exact_args(self, name: str, vals: List[float], n: int):
        if len(vals) != n:
            raise ValueError(f"{name} requiere exactamente {n} argumentos")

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
            # formateo corto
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

def escape_html(s: str) -> str:
    return (s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
            .replace('"',"&quot;").replace("'", "&#39;"))


class SvgBuilder:
    def __init__(self):
        self.nodes: List[Tuple[int, str, float, float]] = []
        self.edges: List[Tuple[int, int]] = []
        self._id = 0

    def add_tree(self, root: ASTNode) -> int:
        return self._add_node_rec(root, depth=0, x_offset=0)[0]

    def _add_node_rec(self, node: ASTNode, depth: int, x_offset: float) -> Tuple[int, float, float]:
        node_id = self._new_id()
        label = self._label(node)

        children_info: List[Tuple[int, float, float]] = []
        if isinstance(node, CallNode) and node.args:
            cur = x_offset
            for ch in node.args:
                cid, ccenter, w = self._add_node_rec(ch, depth+1, cur)
                children_info.append((cid, ccenter, w))
                cur += w
            total_w = sum(w for _,_,w in children_info)
            center = x_offset + total_w / 2.0
            width_units = total_w
        else:
            center = x_offset + 0.5
            width_units = 1

        x_px = center * 120 + 40
        y_px = depth * 100 + 40
        self.nodes.append((node_id, label, x_px, y_px))

        for cid, _, _ in children_info:
            self.edges.append((node_id, cid))

        return (node_id, center, width_units)

    def _label(self, node: ASTNode) -> str:
        if isinstance(node, NumberNode):
            return f"{node.value:g}"
        if isinstance(node, CallNode):
            return node.name
        return "?"

    def _new_id(self) -> int:
        self._id += 1
        return self._id

    def to_svg(self, path: str):
        if not self.nodes:
            with open(path, "w") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200"></svg>')
            return
        max_x = int(max(x for _,_,x,_ in self.nodes) + 80)
        max_y = int(max(y for _,_,_,y in self.nodes) + 80)
        parts: List[str] = []
        parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{max_x}" height="{max_y}">')
        for pid, cid in self.edges:
            px, py = self._find(pid)
            cx, cy = self._find(cid)
            parts.append(f'<line x1="{px}" y1="{py+20}" x2="{cx}" y2="{cy-20}" stroke="#555" stroke-width="2"/>' )
        for nid, label, x, y in self.nodes:
            parts.append(f'<rect x="{x-40}" y="{y-20}" width="80" height="40" rx="8" ry="8" fill="#eef" stroke="#99c"/>' )
            parts.append(f'<text x="{x}" y="{y+5}" text-anchor="middle" font-family="Arial" font-size="14">{escape_html(label)}</text>')
        parts.append("</svg>")
        with open(path, "w") as f:
            f.write("\n".join(parts))

    def _find(self, nid: int) -> Tuple[float, float]:
        for i in self.nodes:
            if i[0] == nid:
                return (i[2], i[3])
        return (0.0, 0.0)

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
            linea_global += 1
            continue

        entradas.append(linea.strip())

        # Lexer por línea
        lex = Lexer(linea, line_start=linea_global)
        tokens: List[Token] = []
        while True:
            t = lex.next_token()
            tokens.append(t)
            if t.type == TOK_EOF:
                break
        errores_lex_total.extend(lex.errors)

        # Parser
        p = Parser(tokens)
        exprs = p.parse_program()
        errores_sint_total.extend(p.errors)

        # Primera expresión válida
        root: Optional[ASTNode] = None
        for e in exprs:
            if e is not None:
                root = e
                break
        ast_raices.append(root)

        # Evaluación
        if root is None or p.errors:
            resultados.append(None)
            if p.errors:
                eval_errors_por_idx[len(entradas)] = "; ".join([e[0] for e in p.errors])
            else:
                eval_errors_por_idx[len(entradas)] = "Sin árbol evaluable para esta línea."
        else:
            try:
                val = ev.eval(root)
                resultados.append(val)
            except Exception as ex:
                resultados.append(None)
                eval_errors_por_idx[len(entradas)] = str(ex)

        linea_global += 1

    return entradas, resultados, errores_lex_total, errores_sint_total, ast_raices, eval_errors_por_idx


def construir_arbol_svg(ast_raices: List[Optional[ASTNode]], path_svg: str):
    if not ast_raices:
        SvgBuilder().to_svg(path_svg)
        return
    valid = [r for r in ast_raices if r is not None]
    if not valid:
        SvgBuilder().to_svg(path_svg)
        return
    if len(valid) == 1:
        b = SvgBuilder()
        b.add_tree(valid[0])
        b.to_svg(path_svg)
        return
    pseudo = CallNode("PROGRAMA", valid)
    b = SvgBuilder()
    b.add_tree(pseudo)
    b.to_svg(path_svg)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Analizador Léxico Proyecto 2 (LFA)")
        self.geometry("900x600")
        self._ruta_actual: Optional[str] = None

        # Menú
        barra = tk.Menu(self)
        self.config(menu=barra)

        m_archivo = tk.Menu(barra, tearoff=0)
        m_archivo.add_command(label="Abrir", command=self.abrir_archivo)
        m_archivo.add_command(label="Guardar", command=self.guardar)
        m_archivo.add_command(label="Guardar Como", command=self.guardar_como)
        barra.add_cascade(label="Archivo", menu=m_archivo)

        m_acciones = tk.Menu(barra, tearoff=0)
        m_acciones.add_command(label="Analizar", command=self.analizar)
        barra.add_cascade(label="Acciones", menu=m_acciones)

        m_docs = tk.Menu(barra, tearoff=0)
        m_docs.add_command(label="Manual de Usuario (PDF)", command=lambda: self.abrir_pdf("ManualUsuario.pdf"))
        m_docs.add_command(label="Manual Técnico (PDF)", command=lambda: self.abrir_pdf("ManualTecnico.pdf"))
        barra.add_cascade(label="Documentación", menu=m_docs)

        barra.add_command(label="Ayuda", command=self.ayuda)

        # Área de texto
        self.texto = tk.Text(self, wrap="word", font=("Consolas", 11))
        self.texto.pack(fill="both", expand=True, padx=8, pady=8)

        # Barra inferior
        self.status = tk.Label(self, text="Listo", anchor="w")
        self.status.pack(fill="x")

    def abrir_archivo(self):
        ruta = filedialog.askopenfilename(
            title="Abrir archivo",
            filetypes=[("Texto", "*.txt *.lfa *.code *.inp *.src *.data"), ("Todos", "*.*")]
        )
        if not ruta:
            return
        try:
            with open(ruta, "r") as f:
                contenido = f.read()
            self.texto.delete("1.0", tk.END)
            self.texto.insert(tk.END, contenido)
            self._ruta_actual = ruta
            self.status.config(text=f"Abierto: {os.path.basename(ruta)}")
        except Exception as ex:
            messagebox.showerror("Error", f"No se pudo abrir el archivo:\n{ex}")

    def guardar(self):
        if not self._ruta_actual:
            return self.guardar_como()
        try:
            with open(self._ruta_actual, "w", encoding="utf-8") as f:
                f.write(self.texto.get("1.0", tk.END))
            self.status.config(text=f"Guardado: {os.path.basename(self._ruta_actual)}")
        except Exception as ex:
            messagebox.showerror("Error", f"No se pudo guardar el archivo:\n{ex}")

    def guardar_como(self):
        ruta = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Texto", "*.txt"), ("Todos", "*.*")])
        if not ruta:
            return
        try:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(self.texto.get("1.0", tk.END))
            self._ruta_actual = ruta
            self.status.config(text=f"Guardado como: {os.path.basename(ruta)}")
        except Exception as ex:
            messagebox.showerror("Error", f"No se pudo guardar:\n{ex}")

    def analizar(self):
        contenido = self.texto.get("1.0", tk.END)
        salidas_dir = os.path.join(os.getcwd(), "salidas")
        os.makedirs(salidas_dir, exist_ok=True)

        equipo = os.environ.get("LFA_EQUIPO", "XX")
        ruta_result = os.path.join(salidas_dir, "Resultados.html")
        ruta_errors = os.path.join(salidas_dir, f"ERRORES_{equipo}.html")
        ruta_svg    = os.path.join(salidas_dir, "Diagrama.svg")

        entradas, resultados, err_lex, err_sint, asts, eval_errs = analizar_texto(contenido)
        generar_resultados_html(ruta_result, entradas, resultados, eval_errs)
        generar_errores_html(ruta_errors, err_lex, err_sint)
        construir_arbol_svg(asts, ruta_svg)

        msg = [
            f"{len(entradas)} expresión(es) procesada(s)",
            f"léxicos: {len(err_lex)}",
            f"sintácticos: {len(err_sint)}",
            f"salidas: {salidas_dir}"
        ]
        messagebox.showinfo(
            "Análisis",
            "Análisis completado.\n- " + "\n- ".join(msg) +
            "\n• Resultados.html\n• ERRORES_XX.html (o tu equipo)\n• Diagrama.svg"
        )
        self.status.config(text=" | ".join(msg))

    def abrir_pdf(self, nombre: str):
        ruta = os.path.join(os.getcwd(), nombre)
        if not os.path.exists(ruta):
            messagebox.showwarning("Documento no encontrado", f"No se encontró {nombre} en la carpeta del proyecto.")
            return
        try:
            if os.name == 'nt':
                os.startfile(ruta)
            elif os.name == 'posix':
                opener = "open" if "darwin" in os.sys.platform else "xdg-open"
                os.system(f'{opener} "{ruta}"')
            else:
                messagebox.showinfo("Abrir archivo", f"Abre manual manualmente: {ruta}")
        except Exception as ex:
            messagebox.showerror("Error", f"No se pudo abrir el PDF:\n{ex}")

    def ayuda(self):
        messagebox.showinfo(
            "Ayuda",
            "Analizador de Operaciones Aritméticas (LFA)\n"
            "Desarrolladores: (agrega tus datos aquí)\n\n"
            "Usa Archivo > Abrir para cargar código fuente.\n"
            "Presiona Analizar para generar Resultados.html, ERRORES_XX.html y Diagrama.svg."
        )

def _self_tests():
    pruebas = [
        ("SUMA(2,3)", 5.0),
        ("RESTA(10,3,2)", 5.0),
        ("MULTIPLICACION(2,3,4)", 24.0),
        ("DIVISION(12,3,2)", 2.0),
        ("POTENCIA(2,10)", 1024.0),
        ("RAIZ(16,2)", 4.0),
        ("INVERSO(2)", 0.5),
        ("MOD(10,3)", 1.0),
        ("(SUMA(1,2))", 3.0),
    ]
    errores = [
        "DIVISION(1,0)",
        "DIVISION(1,1e-14)",
        "INVERSO(0)",
        "MOD(10,0)",
        "RAIZ(-8,2)",
        "RAIZ(9,2.0000001)",
        "12.",
        "?)",
    ]
    texto = "\n".join([p[0] for p in pruebas] + errores)
    entradas, resultados, err_lex, err_sint, asts, eval_errs = analizar_texto(texto)
    salidas_dir = os.path.join(os.getcwd(), "salidas")
    os.makedirs(salidas_dir, exist_ok=True)
    ruta_result = os.path.join(salidas_dir, "Resultados.html")
    ruta_errors = os.path.join(salidas_dir, "ERRORES_SELFTEST.html")
    ruta_svg    = os.path.join(salidas_dir, "Diagrama_selftest.svg")
    generar_resultados_html(ruta_result, entradas, resultados, eval_errs)
    generar_errores_html(ruta_errors, err_lex, err_sint)
    construir_arbol_svg(asts, ruta_svg)

    # Verificación simple en consola
    ok = True
    for (expr, esperado), res in zip(pruebas, resultados[:len(pruebas)]):
        if res is None or abs(res - esperado) > 1e-9:
            print(f"[FALLO] {expr} -> {res} (esperado {esperado})")
            ok = False
    if ok:
        print("[OK] Pruebas básicas numéricas pasaron.")
    print(f"Se generaron archivos en: {salidas_dir}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        _self_tests()
    else:
        App().mainloop()
