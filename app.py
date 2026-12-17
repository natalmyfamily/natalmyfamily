from datetime import date, datetime, timedelta
import html as html_lib
import json
import os
import random
import sqlite3
from zoneinfo import ZoneInfo
from flask import Flask, g, redirect, render_template_string, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "n4t4l-c4s4-d4-c1b3l3-2026-f4m1l14-s3gr3d0-987654",
)

TZ_BR = ZoneInfo("America/Sao_Paulo")
DATA_NATAL = date(2026, 12, 24)
HORA_VIRADA_DIA = 7

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "natal_myfamily.db")
FOTOS_DIR = os.path.join(BASE_DIR, "static", "fotos")
STATIC_DIR = os.path.join(BASE_DIR, "static")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

CONTAS_FIXAS = [
    {"nome": "Ju", "login": "ju.natal", "senha": "myfamilyju", "eh_anfitria": False, "foto_base": "ju"},
    {"nome": "Rapha", "login": "rapha.natal", "senha": "myfamilyrapha", "eh_anfitria": False, "foto_base": "rapha"},
    {"nome": "Cibele", "login": "cibele.natal", "senha": "myfamilycibele", "eh_anfitria": True, "foto_base": "cibele"},
    {"nome": "Alê", "login": "ale.natal", "senha": "myfamilyale", "eh_anfitria": False, "foto_base": "ale"},
    {"nome": "Biel", "login": "biel.natal", "senha": "myfamilybiel", "eh_anfitria": False, "foto_base": "biel"},
]

PERGUNTAS_DIA4 = [
    {"chave": "p1", "titulo": "1. Sumir ou demorar horas para responder no grupo?"},
    {"chave": "p2", "titulo": "2. Rir na hora errada ou entregar uma dica sem querer?"},
    {"chave": "p3", "titulo": "3. Pedir repeteco ou atacar as sobremesas primeiro?"},
    {"chave": "p4", "titulo": "4. Exagerar um detalhe ou aumentar uma história na conversa?"},
]

ERROS_SETES = [
    {"id": 1, "x": 26.0, "y": 9.5, "raio": 9.0, "nome": "Aviãozinho no céu"},
    {"id": 2, "x": 72.0, "y": 20.0, "raio": 9.0, "nome": "Macaco na árvore"},
    {"id": 3, "x": 19.5, "y": 37.0, "raio": 8.5, "nome": "Chifres na mulher à esquerda"},
    {"id": 4, "x": 63.0, "y": 46.5, "raio": 8.5, "nome": "Borboleta"},
    {"id": 5, "x": 76.5, "y": 73.0, "raio": 8.5, "nome": "Bengala do homem de óculos"},
    {"id": 6, "x": 50.5, "y": 94.0, "raio": 9.0, "nome": "Bola no chão"},
    {"id": 7, "x": 7.0, "y": 86.5, "raio": 9.0, "nome": "Flor na grama"},
]

FRASES_CARD_POR_DIA: dict[int, list[str]] = {
    7: [
        "Nunca é tarde para recomeçar, mudar de caminho e se tornar alguém melhor. Que o Natal nos lembre que sempre existe uma nova oportunidade.",
    ],
    6: [
        "Às vezes, estamos tão preocupados com aquilo que nos falta que esquecemos de agradecer por tudo que já conquistamos.",
    ],
    5: [
        "Antes de julgar alguém, tente entender o que essa pessoa está sentindo. Nem toda atitude revela quem alguém é, às vezes revela apenas o que está enfrentando.",
    ],
    4: [
        "Não deixe o orgulho ou a vergonha te impedirem de conversar com sua família principalmente sua mãe. Ela também precisa saber o que se passa no seu coração.",
    ],
    3: [
        "Se este ano não foi fácil, reconheça sua força. Você enfrentou dias que imaginou não conseguir superar e chegou até aqui.",
    ],
    2: [
        "Não leve para o próximo ano pesos que você já pode deixar para trás. Perdoar, aceitar e seguir em frente também são formas de encontrar paz.",
    ],
    1: [
        "Que a gente nunca se esqueça: o verdadeiro espírito do Natal não está no valor dos presentes, mas no amor que compartilhamos, nas pessoas que temos e nos momentos que vivemos.",
    ],
}


def usa_postgres() -> bool:
    return bool(DATABASE_URL)


class ConexaoBanco:
    def __init__(self):
        self.is_pg = usa_postgres()
        if self.is_pg:
            if psycopg is None:
                raise RuntimeError("Instale psycopg[binary] para usar DATABASE_URL com PostgreSQL.")
            self.conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        else:
            self.conn = sqlite3.connect(DB_PATH)
            self.conn.row_factory = sqlite3.Row

    def _sql(self, query: str) -> str:
        if self.is_pg:
            return query.replace("?", "%s")
        return query

    def execute(self, query: str, params: tuple = ()):
        sql = self._sql(query)
        if self.is_pg:
            cur = self.conn.cursor()
            cur.execute(sql, params)
            return cur
        return self.conn.execute(sql, params)

    def commit(self):
        self.conn.commit()

    def close(self):
        self.conn.close()


def agora_br() -> datetime:
    return datetime.now(TZ_BR)


def data_atual_contagem() -> date:
    return (agora_br() - timedelta(hours=HORA_VIRADA_DIA)).date()


def get_db() -> ConexaoBanco:
    if "db" not in g:
        g.db = ConexaoBanco()
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def buscar_url_foto(nome_pessoa: str) -> str | None:
    mapa_slug = {
        "ju": "ju",
        "rapha": "rapha",
        "cibele": "cibele",
        "alê": "ale",
        "ale": "ale",
        "biel": "biel",
    }
    slug = mapa_slug.get(nome_pessoa.strip().lower(), nome_pessoa.strip().lower())
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        caminho = os.path.join(FOTOS_DIR, f"{slug}{ext}")
        if os.path.isfile(caminho):
            return url_for("static", filename=f"fotos/{slug}{ext}")
    return None


def buscar_url_extra1() -> str | None:
    caminho = os.path.join(FOTOS_DIR, "extra1.png")
    if os.path.isfile(caminho):
        return url_for("static", filename="fotos/extra1.png")
    return None


def buscar_url_musica_mp3() -> str | None:
    caminho = os.path.join(STATIC_DIR, "natal.mp3")
    if os.path.isfile(caminho):
        return url_for("static", filename="natal.mp3")
    return None


def buscar_urls_sete_erros() -> tuple[str | None, str | None]:
    orig_url = None
    edit_url = None
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        c_orig = os.path.join(FOTOS_DIR, f"sete_erros_original{ext}")
        if not orig_url and os.path.isfile(c_orig):
            orig_url = url_for("static", filename=f"fotos/sete_erros_original{ext}")
        c_edit = os.path.join(FOTOS_DIR, f"sete_erros_editada{ext}")
        if not edit_url and os.path.isfile(c_edit):
            edit_url = url_for("static", filename=f"fotos/sete_erros_editada{ext}")
    return orig_url, edit_url


def init_db():
    os.makedirs(FOTOS_DIR, exist_ok=True)
    db = ConexaoBanco()
    pk_col = "SERIAL PRIMARY KEY" if db.is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"

    db.execute(
        f"""
        CREATE TABLE IF NOT EXISTS usuarios (
            id {pk_col},
            nome TEXT NOT NULL,
            login TEXT UNIQUE NOT NULL,
            senha_hash TEXT NOT NULL,
            eh_anfitria INTEGER NOT NULL DEFAULT 0,
            amigo_secreto TEXT
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS respostas_dia4 (
            usuario_id INTEGER PRIMARY KEY,
            p1 TEXT NOT NULL DEFAULT '',
            p2 TEXT NOT NULL DEFAULT '',
            p3 TEXT NOT NULL DEFAULT '',
            p4 TEXT NOT NULL DEFAULT '',
            atualizado_em TEXT,
            FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS qualidades_dia5 (
            autor_id INTEGER NOT NULL,
            alvo_nome TEXT NOT NULL,
            texto TEXT NOT NULL DEFAULT '',
            atualizado_em TEXT,
            PRIMARY KEY (autor_id, alvo_nome),
            FOREIGN KEY (autor_id) REFERENCES usuarios (id)
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS ideias_natal_dia3 (
            usuario_id INTEGER PRIMARY KEY,
            ideia TEXT NOT NULL DEFAULT '',
            atualizado_em TEXT,
            FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        )
        """
    )
    for conta in CONTAS_FIXAS:
        senha_hash = generate_password_hash(conta["senha"])
        anfitria_int = 1 if conta["eh_anfitria"] else 0
        existe = db.execute(
            "SELECT id FROM usuarios WHERE LOWER(login) = LOWER(?)",
            (conta["login"],),
        ).fetchone()
        if existe:
            db.execute(
                "UPDATE usuarios SET nome = ?, senha_hash = ?, eh_anfitria = ? WHERE id = ?",
                (conta["nome"], senha_hash, anfitria_int, existe["id"]),
            )
        else:
            db.execute(
                "INSERT INTO usuarios (nome, login, senha_hash, eh_anfitria) VALUES (?, ?, ?, ?)",
                (conta["nome"], conta["login"], senha_hash, anfitria_int),
            )
    db.commit()
    db.close()


def sortear_se_possivel(db: ConexaoBanco):
    usuarios = db.execute("SELECT id, nome, amigo_secreto FROM usuarios ORDER BY id").fetchall()
    if len(usuarios) < 2:
        return
    nomes = [u["nome"] for u in usuarios]
    if all(u["amigo_secreto"] for u in usuarios):
        pares = [u["amigo_secreto"] for u in usuarios]
        if len(set(pares)) == len(nomes) and all(a != b for a, b in zip(nomes, pares)):
            return
    sorteados = nomes[:]
    for _ in range(300):
        random.shuffle(sorteados)
        if all(a != b for a, b in zip(nomes, sorteados)):
            for u, amigo in zip(usuarios, sorteados):
                db.execute("UPDATE usuarios SET amigo_secreto = ? WHERE id = ?", (amigo, u["id"]))
            db.commit()
            return


def montar_mensagem(dias_restantes: int, nome_usuario: str, amigo_secreto: str | None, todos_nomes: list[str]):
    demais = [n for n in todos_nomes if n.lower() != nome_usuario.lower()]
    lista_demais = (
        ", ".join(demais[:-1]) + f" e {demais[-1]}"
        if len(demais) > 1
        else (demais[0] if demais else "a família")
    )
    amigo_txt = amigo_secreto or "ainda em sorteio"

    if dias_restantes > 7:
        return (
            f"Faltam {dias_restantes} dias para o Natal na Casa da Cibele.\n"
            f"A contagem oficial começa em {(DATA_NATAL - timedelta(days=7)).strftime('%d/%m/%Y')}.\n"
            f"Volte no dia da contagem para saber o próximo!"
        )
    if dias_restantes == 7:
        return (
            "Faltam 7 dias para o Natal na Casa da Cibele.\n"
            "Começou a contagem regressiva da família!\n"
            "Aquecimento liberado: encontre os 7 erros na foto da família aqui embaixo!"
        )
    if dias_restantes == 6:
        return (
            "Faltam 6 dias para o Natal da Casa da Cibele.\n"
            "O sorteio do amigo secreto chegou! Guarde segredo — volte amanhã no site para saber o próximo!"
        )
    if dias_restantes == 5:
        return (
            f"Faltam 5 dias para o Natal.\n"
            f"Missão do dia: escreva nas caixinhas abaixo uma qualidade boa sobre cada pessoa ({lista_demais}).\n"
            f"No Natal cada um vai ver o que escreveram sobre si!"
        )
    if dias_restantes == 4:
        return (
            f"Faltam 4 dias para o Natal.\n"
            f"Missão do dia — Quem é mais provável de... (vale votar e zoar com o pessoal {lista_demais} no dia 24):\n"
            "Preencha sua caixinha abaixo para guardar seus palpites!"
        )
    if dias_restantes == 3:
        return (
            "Faltam 3 dias para o Natal.\n"
            "Fiquei sem ideia do que fazer no dia 3. Fiquei sem ideia.\n"
            "Tem alguma ideia de algo para fazermos no Natal?"
        )
    if dias_restantes == 2:
        return (
            f"Faltam 2 dias para o Natal.\n"
            f"Confira tudo: detalhe/presente do amigo secreto ({amigo_txt}) e suas anotações para {lista_demais}.\n"
            f"Aqueça com o jogo da memória aqui embaixo — volte amanhã no site para saber o próximo!"
        )
    if dias_restantes == 1:
        return (
            "Falta APENAS 1 DIA para o Natal na Casa da Cibele!\n"
            "Tá chegando a hora! Segure a ansiedade e não dê bandeira antes da hora."
        )
    return (
        f"Chegou o grande dia do Natal na Casa da Cibele!\n"
        f"Seu amigo secreto: {amigo_txt}."
    )


def render_card_frase_dia(restantes: int) -> str:
    frases = FRASES_CARD_POR_DIA.get(restantes)
    if not frases:
        return ""

    frases_html = "".join(
        f"<div class='card-frase-texto'>“{html_lib.escape(frase)}”</div>"
        for frase in frases
    )

    return f"""
    <div class="card-frase-wrap" id="cardFraseDia{restantes}">
      <button type="button" class="card-frase-gatilho" id="btnAbrirCard{restantes}" onclick="alternarCardFrase({restantes})" aria-expanded="false">
        <span class="card-frase-esq">
          <span class="card-frase-icone" id="iconeCard{restantes}">💌</span>
          <span>
            <span class="card-frase-titulo">Card da frase do dia</span>
            <span class="card-frase-sub" id="subCard{restantes}">Clique para abrir sua mensagem do dia</span>
          </span>
        </span>
        <span class="card-frase-acao" id="acaoCard{restantes}">Abrir ▾</span>
      </button>
      <div class="card-frase-conteudo" id="conteudoCard{restantes}" hidden>
        {frases_html}
      </div>
    </div>

    <script>
      (function() {{
        window.alternarCardFrase = function(dia) {{
          const conteudo = document.getElementById("conteudoCard" + dia);
          const botao = document.getElementById("btnAbrirCard" + dia);
          const acao = document.getElementById("acaoCard" + dia);
          const icone = document.getElementById("iconeCard" + dia);
          const sub = document.getElementById("subCard" + dia);
          if (!conteudo || !botao) return;
          const vaiAbrir = conteudo.hasAttribute("hidden");
          if (vaiAbrir) {{
            conteudo.removeAttribute("hidden");
            botao.setAttribute("aria-expanded", "true");
            botao.classList.add("aberto");
            if (acao) acao.textContent = "Fechar ▴";
            if (icone) icone.textContent = "✨";
            if (sub) sub.textContent = "Clique novamente para recolher";
          }} else {{
            conteudo.setAttribute("hidden", "");
            botao.setAttribute("aria-expanded", "false");
            botao.classList.remove("aberto");
            if (acao) acao.textContent = "Abrir ▾";
            if (icone) icone.textContent = "💌";
            if (sub) sub.textContent = "Clique para abrir sua mensagem do dia";
          }}
        }};
      }})();
    </script>
    """


def render_bloco_sete_erros() -> str:
    orig_url, edit_url = buscar_urls_sete_erros()
    if not orig_url or not edit_url:
        return """
        <div class="sete-erros-box" id="seteErrosBox">
          <div class="sete-erros-tag">🔍 Jogo dos 7 Erros</div>
          <p class="caixinha-sub">
            Salve <strong>sete_erros_original.jpg</strong> (ou .png) e
            <strong>sete_erros_editada.jpg</strong> (ou .png) em <code>static/fotos/</code>.
          </p>
        </div>
        """

    erros_js = json.dumps(ERROS_SETES, ensure_ascii=False)
    orig_esc = html_lib.escape(orig_url, quote=True)
    edit_esc = html_lib.escape(edit_url, quote=True)

    return f"""
    <div class="sete-erros-box" id="seteErrosBox">
      <div class="sete-erros-header">
        <span class="sete-erros-tag">🔍 Jogo dos 7 Erros</span>
        <div class="sete-erros-acoes-topo">
          <span class="stat-pill" id="seteErrosPlacar">Encontrados: 0/7</span>
          <button type="button" class="btn-tela-cheia" id="btnTelaCheiaTopo" onclick="abrirModalSeteErros()">
            ⛶ Tela cheia
          </button>
        </div>
      </div>

      <div class="sete-erros-msg" id="seteErrosMsg">
        Compare as fotos e clique na imagem com erros (ou use o botão Tela cheia).
      </div>

      <div class="sete-erros-grid">
        <div class="painel-foto">
          <div class="legenda-foto">Original</div>
          <img src="{orig_esc}" alt="Foto original" />
        </div>
        <div class="painel-foto">
          <div class="legenda-foto">Com 7 erros</div>
          <div class="area-clique-erros" id="areaCliqueErros">
            <img src="{edit_esc}" alt="Foto com 7 erros" />
          </div>
        </div>
      </div>

      <div class="lista-achados" id="listaAchados7"></div>

      <div class="memoria-acoes">
        <button type="button" class="btn-memoria" onclick="reiniciarSeteErros()">
          🔄 Reiniciar jogo dos 7 erros
        </button>
      </div>
    </div>

    <div class="modal-sete-erros" id="modalSeteErros" aria-hidden="true">
      <div class="modal-sete-erros-topo">
        <span class="stat-pill" id="modalPlacar7">Encontrados: 0/7</span>
        <button type="button" class="btn-fechar-modal" onclick="fecharModalSeteErros()">
          ✕ Fechar
        </button>
      </div>
      <div class="modal-sete-erros-msg" id="modalMsg7">
        Clique na imagem onde estiver cada erro!
      </div>
      <div class="modal-foto-wrap">
        <div class="area-clique-erros" id="areaCliqueModal7">
          <img src="{edit_esc}" alt="Foto com 7 erros em tela cheia" />
        </div>
      </div>
    </div>

    <script>
      (function() {{
        const erros = {erros_js};
        let encontrados = new Set();

        function moverModalParaBody() {{
          const modal = document.getElementById("modalSeteErros");
          if (modal && modal.parentElement !== document.body) {{
            document.body.appendChild(modal);
          }}
          return modal;
        }}

        function renderMarcadoresEm(containerEl) {{
          if (!containerEl) return;
          containerEl.querySelectorAll(".marcador-erro").forEach(el => el.remove());
          erros.forEach(function(item) {{
            if (!encontrados.has(item.id)) return;
            const pin = document.createElement("div");
            pin.className = "marcador-erro";
            pin.style.left = item.x + "%";
            pin.style.top = item.y + "%";
            pin.title = item.nome;
            pin.textContent = "✓";
            containerEl.appendChild(pin);
          }});
        }}

        function sincronizarMarcadores() {{
          renderMarcadoresEm(document.getElementById("areaCliqueErros"));
          renderMarcadoresEm(document.getElementById("areaCliqueModal7"));
        }}

        function atualizarListaAchados() {{
          const listaEl = document.getElementById("listaAchados7");
          if (!listaEl) return;
          if (encontrados.size === 0) {{
            listaEl.innerHTML = "";
            return;
          }}
          const chips = erros
            .filter(e => encontrados.has(e.id))
            .map(e => "<span class='chip-achado'>✓ " + e.nome + "</span>");
          listaEl.innerHTML = chips.join("");
        }}

        function atualizarPlacar7(textoExtra) {{
          const rotulo = "Encontrados: " + encontrados.size + "/" + erros.length;
          const placar = document.getElementById("seteErrosPlacar");
          const placarModal = document.getElementById("modalPlacar7");
          if (placar) placar.textContent = rotulo;
          if (placarModal) placarModal.textContent = rotulo;

          let msgFinal = textoExtra;
          if (!msgFinal && encontrados.size === erros.length) {{
            msgFinal = "Show! Você achou todos os " + erros.length + " erros!";
          }}
          if (msgFinal) {{
            const msg = document.getElementById("seteErrosMsg");
            const msgModal = document.getElementById("modalMsg7");
            if (msg) msg.textContent = msgFinal;
            if (msgModal) msgModal.textContent = msgFinal;
          }}
          atualizarListaAchados();
        }}

        function processarCliqueNaArea(ev, area) {{
          if (!area) return;
          const rect = area.getBoundingClientRect();
          if (rect.width <= 0 || rect.height <= 0) return;

          const cliqueX = ((ev.clientX - rect.left) / rect.width) * 100;
          const cliqueY = ((ev.clientY - rect.top) / rect.height) * 100;

          let achouNovo = null;
          for (const item of erros) {{
            if (encontrados.has(item.id)) continue;
            const dist = Math.hypot(cliqueX - item.x, cliqueY - item.y);
            if (dist <= (item.raio || 8.5)) {{
              achouNovo = item;
              break;
            }}
          }}

          if (achouNovo) {{
            encontrados.add(achouNovo.id);
            sincronizarMarcadores();
            if (encontrados.size < erros.length) {{
              atualizarPlacar7("Acertou: " + achouNovo.nome + " (" + encontrados.size + "/" + erros.length + ").");
            }} else {{
              atualizarPlacar7("Show! Você achou todos os " + erros.length + " erros!");
            }}
          }} else if (encontrados.size < erros.length) {{
            atualizarPlacar7("Não é esse ponto — continue procurando (" + encontrados.size + "/" + erros.length + ").");
          }}
        }}

        window.abrirModalSeteErros = function() {{
          const modal = moverModalParaBody();
          if (!modal) return;
          modal.classList.add("aberto");
          modal.setAttribute("aria-hidden", "false");
          document.body.style.overflow = "hidden";
          sincronizarMarcadores();
          if (modal.requestFullscreen && !document.fullscreenElement) {{
            modal.requestFullscreen().catch(function() {{}});
          }}
        }};

        window.fecharModalSeteErros = function() {{
          const modal = document.getElementById("modalSeteErros");
          if (document.fullscreenElement && document.exitFullscreen) {{
            document.exitFullscreen().catch(function() {{}});
          }}
          if (!modal) return;
          modal.classList.remove("aberto");
          modal.setAttribute("aria-hidden", "true");
          document.body.style.overflow = "";
        }};

        window.reiniciarSeteErros = function() {{
          encontrados = new Set();
          sincronizarMarcadores();
          atualizarPlacar7("Compare as fotos e clique na imagem com erros (ou use o botão Tela cheia).");
        }};

        function inicializarEventosSeteErros() {{
          moverModalParaBody();
          const areaNormal = document.getElementById("areaCliqueErros");
          const areaModal = document.getElementById("areaCliqueModal7");
          if (areaNormal && !areaNormal.dataset.bound) {{
            areaNormal.dataset.bound = "1";
            areaNormal.addEventListener("click", function(ev) {{
              processarCliqueNaArea(ev, areaNormal);
            }});
          }}
          if (areaModal && !areaModal.dataset.bound) {{
            areaModal.dataset.bound = "1";
            areaModal.addEventListener("click", function(ev) {{
              processarCliqueNaArea(ev, areaModal);
            }});
          }}
          atualizarPlacar7();
        }}

        document.addEventListener("keydown", function(ev) {{
          if (ev.key === "Escape") {{
            const modal = document.getElementById("modalSeteErros");
            if (modal && modal.classList.contains("aberto")) {{
              window.fecharModalSeteErros();
            }}
          }}
        }});

        if (document.readyState === "loading") {{
          document.addEventListener("DOMContentLoaded", inicializarEventosSeteErros);
        }} else {{
          inicializarEventosSeteErros();
        }}
      }})();
    </script>
    """


def render_bloco_pessoas_dia(
    db: ConexaoBanco,
    autor_id: int,
    todos_nomes: list[str],
    nome_usuario: str,
    tabela: str,
    acao_nome: str,
    tag_texto: str,
    sub_texto: str,
    placeholder_texto: str,
    btn_texto: str,
    salvo_sucesso: bool,
) -> str:
    demais = [n for n in todos_nomes if n.lower() != nome_usuario.lower()]
    rows = db.execute(
        f"SELECT alvo_nome, texto, atualizado_em FROM {tabela} WHERE autor_id = ?",
        (autor_id,),
    ).fetchall()
    mapa_textos = {r["alvo_nome"].strip().lower(): r["texto"] for r in rows}
    atualizado_em = next((r["atualizado_em"] for r in rows if r["atualizado_em"]), None)
    meta_txt = f"Salvo às {atualizado_em}" if atualizado_em else "Ainda não salvo"

    cards_html = []
    for idx, pessoa in enumerate(demais, start=1):
        valor_atual = mapa_textos.get(pessoa.strip().lower(), "")
        val_escapado = html_lib.escape(valor_atual, quote=True)
        pessoa_esc = html_lib.escape(pessoa)
        campo_id = f"{acao_nome}_{idx}"
        cards_html.append(
            f"""
            <div class="pergunta-card">
              <label for="{campo_id}">Para {pessoa_esc}</label>
              <input
                id="{campo_id}"
                type="text"
                name="alvo_{html_lib.escape(pessoa, quote=True)}"
                value="{val_escapado}"
                placeholder="{html_lib.escape(placeholder_texto, quote=True)}"
              />
            </div>
            """
        )

    aviso_salvo = (
        "<div class='salvo-ok'>✅ Salvo com sucesso!</div>"
        if salvo_sucesso
        else ""
    )

    return f"""
    <div class="caixinha-box" id="{html_lib.escape(acao_nome)}Box">
      <div class="caixinha-header">
        <span class="caixinha-tag">{html_lib.escape(tag_texto)}</span>
        <span class="caixinha-meta">{html_lib.escape(meta_txt)}</span>
      </div>
      <p class="caixinha-sub">{html_lib.escape(sub_texto)}</p>
      {aviso_salvo}
      <form method="post" action="{url_for('painel')}">
        <input type="hidden" name="acao" value="{html_lib.escape(acao_nome, quote=True)}" />
        {''.join(cards_html)}
        <button type="submit" class="btn-caixinha">{html_lib.escape(btn_texto)}</button>
      </form>
    </div>
    """


def render_bloco_caixinha_dia4(db: ConexaoBanco, user_id: int, salvo_sucesso: bool) -> str:
    row = db.execute(
        "SELECT p1, p2, p3, p4, atualizado_em FROM respostas_dia4 WHERE usuario_id = ?",
        (user_id,),
    ).fetchone()
    valores = {
        "p1": row["p1"] if row else "",
        "p2": row["p2"] if row else "",
        "p3": row["p3"] if row else "",
        "p4": row["p4"] if row else "",
    }
    atualizado_txt = f"Salvo às {row['atualizado_em']}" if (row and row["atualizado_em"]) else "Ainda não respondido"

    campos_html = []
    for item in PERGUNTAS_DIA4:
        chave = item["chave"]
        titulo = item["titulo"]
        val_escapado = html_lib.escape(valores[chave], quote=True)
        campos_html.append(
            f"""
            <div class="pergunta-card">
              <label for="campo_{chave}">{html_lib.escape(titulo)}</label>
              <input
                id="campo_{chave}"
                type="text"
                name="{chave}"
                value="{val_escapado}"
                placeholder="Escreva o nome..."
              />
            </div>
            """
        )

    aviso_salvo = (
        "<div class='salvo-ok'>✅ Respostas salvas na caixinha do Dia 4!</div>"
        if salvo_sucesso
        else ""
    )

    return f"""
    <div class="caixinha-box" id="caixinhaDia4">
      <div class="caixinha-header">
        <span class="caixinha-tag">💬 Caixinha de Perguntas — Dia 4</span>
        <span class="caixinha-meta">{html_lib.escape(atualizado_txt)}</span>
      </div>
      <p class="caixinha-sub">
        Responda aqui mesmo no site. Suas respostas ficam salvas para puxarmos assunto na noite do dia 24.
      </p>
      {aviso_salvo}
      <form method="post" action="{url_for('painel')}">
        <input type="hidden" name="acao" value="salvar_dia4" />
        {''.join(campos_html)}
        <button type="submit" class="btn-caixinha">💾 Salvar minhas respostas</button>
      </form>
    </div>
    """


def render_bloco_dia3_ideia_natal(db: ConexaoBanco, user_id: int, salvo_sucesso: bool) -> str:
    row = db.execute(
        "SELECT ideia, atualizado_em FROM ideias_natal_dia3 WHERE usuario_id = ?",
        (user_id,),
    ).fetchone()
    ideia_atual = row["ideia"] if row else ""
    atualizado_txt = f"Salvo às {row['atualizado_em']}" if (row and row["atualizado_em"]) else "Ainda não enviado"

    aviso_salvo = (
        "<div class='salvo-ok'>✅ Sua ideia para o Natal foi salva!</div>"
        if salvo_sucesso
        else ""
    )

    return f"""
    <div class="caixinha-box" id="blocoDia3">
      <div class="caixinha-header">
        <span class="caixinha-tag">🎄 Ideia para o Natal — Dia 3</span>
        <span class="caixinha-meta">{html_lib.escape(atualizado_txt)}</span>
      </div>
      <p class="caixinha-sub">
        Fiquei sem ideia do que fazer no dia 3. Tem alguma ideia de algo para fazermos no Natal? Escreva aqui:
      </p>
      {aviso_salvo}
      <form method="post" action="{url_for('painel')}">
        <input type="hidden" name="acao" value="salvar_ideia_dia3" />
        <div class="pergunta-card">
          <label for="campoIdeiaNatal">Sua ideia para o dia do Natal</label>
          <input
            id="campoIdeiaNatal"
            type="text"
            name="ideia_natal"
            value="{html_lib.escape(ideia_atual, quote=True)}"
            placeholder="Ex.: jogo de perguntas, amigo secreto, sobremesa especial..."
          />
        </div>
        <button type="submit" class="btn-caixinha">💾 Salvar minha ideia</button>
      </form>
    </div>
    """


def render_bloco_dia1_vespera() -> str:
    return """
    <div class="vespera-box" id="blocoDia1">
      <div class="vespera-badge">⏳ Falta só 1 dia • Tá chegando!</div>
      <div class="vespera-titulo">A contagem regressiva está na reta final</div>
      <p class="vespera-texto">
        Amanhã é o grande dia do Natal na Casa da Cibele. Prepare o coração e guarde o segredo até lá!
      </p>
    </div>
    """


def render_bloco_natal_recebidos(db: ConexaoBanco, nome_usuario: str) -> str:
    qualidades = db.execute(
        """
        SELECT u.nome AS autor_nome, q.texto
        FROM qualidades_dia5 q
        JOIN usuarios u ON u.id = q.autor_id
        WHERE LOWER(q.alvo_nome) = LOWER(?) AND TRIM(q.texto) != ''
        ORDER BY u.id
        """,
        (nome_usuario,),
    ).fetchall()

    if qualidades:
        itens_q = "".join(
            f"<div class='recado-item'><span class='recado-autor'>{html_lib.escape(r['autor_nome'])}:</span> {html_lib.escape(r['texto'])}</div>"
            for r in qualidades
        )
    else:
        itens_q = "<div class='recado-vazio'>Nenhuma qualidade registrada para você ainda.</div>"

    mp3_url = buscar_url_musica_mp3()
    mp3_js = json.dumps(mp3_url)

    return f"""
    <div class="natal-box" id="blocoNatal">
      <div class="natal-secao">
        <div class="natal-cabecalho-secao">
          <div class="natal-titulo">🌟 Você é — o que falaram sobre você</div>
          <button
            type="button"
            class="btn-musica-quadrado"
            id="btnMusicaNatal"
            onclick="alternarMusicaNatal(true)"
            aria-label="Ligar ou desligar música"
            title="Ligar / desligar música"
          >🎵</button>
        </div>
        {itens_q}
      </div>
    </div>

    <script>
      (function() {{
        const mp3Url = {mp3_js};
        let audioEl = null;
        let audioCtx = null;
        let tocando = false;
        let mutadoPeloUsuario = false;
        let loopTimer = null;

        const compassos = [
          [392.00, 1.35], [440.00, 0.45], [392.00, 0.95], [329.63, 1.85],
          [392.00, 1.35], [440.00, 0.45], [392.00, 0.95], [329.63, 1.85],
          [587.33, 1.40], [587.33, 0.90], [493.88, 1.85],
          [523.25, 1.40], [523.25, 0.90], [392.00, 1.85],
          [440.00, 1.40], [440.00, 0.90], [523.25, 1.00], [493.88, 0.45], [440.00, 0.95],
          [392.00, 1.35], [440.00, 0.45], [392.00, 0.95], [329.63, 1.85]
        ];

        function atualizarIconeMusica() {{
          const btn = document.getElementById("btnMusicaNatal");
          if (!btn) return;
          if (tocando && !mutadoPeloUsuario) {{
            btn.textContent = "🎵";
            btn.classList.add("ativo");
          }} else {{
            btn.textContent = "🔇";
            btn.classList.remove("ativo");
          }}
        }}

        function tocarNotaSuave(idx) {{
          if (!tocando || mutadoPeloUsuario || !audioCtx) return;
          const [freq, dur] = compassos[idx % compassos.length];
          const agora = audioCtx.currentTime;

          const osc1 = audioCtx.createOscillator();
          const osc2 = audioCtx.createOscillator();
          const gain = audioCtx.createGain();

          osc1.type = "sine";
          osc2.type = "triangle";
          osc1.frequency.setValueAtTime(freq, agora);
          osc2.frequency.setValueAtTime(freq * 0.5, agora);

          const gainSub = audioCtx.createGain();
          gainSub.gain.setValueAtTime(0.28, agora);

          gain.gain.setValueAtTime(0.0005, agora);
          gain.gain.linearRampToValueAtTime(0.055, agora + 0.16);
          gain.gain.exponentialRampToValueAtTime(0.0005, agora + dur);

          osc1.connect(gain);
          osc2.connect(gainSub);
          gainSub.connect(gain);
          gain.connect(audioCtx.destination);

          osc1.start(agora);
          osc2.start(agora);
          osc1.stop(agora + dur + 0.04);
          osc2.stop(agora + dur + 0.04);

          loopTimer = setTimeout(function() {{
            tocarNotaSuave(idx + 1);
          }}, dur * 1000 + 60);
        }}

        function iniciarReproducao(automatico) {{
          if (mutadoPeloUsuario) return;

          if (mp3Url) {{
            if (!audioEl) {{
              audioEl = new Audio(mp3Url);
              audioEl.loop = true;
              audioEl.volume = 0.55;
            }}
            audioEl.play().then(function() {{
              tocando = true;
              atualizarIconeMusica();
            }}).catch(function() {{
              tocando = false;
              atualizarIconeMusica();
              if (automatico) {{
                armarDesbloqueioInteracao();
              }}
            }});
            return;
          }}

          const AudioContext = window.AudioContext || window.webkitAudioContext;
          if (!AudioContext) return;
          if (!audioCtx) {{
            audioCtx = new AudioContext();
          }}
          if (audioCtx.state === "suspended") {{
            audioCtx.resume().then(function() {{
              if (!mutadoPeloUsuario && !tocando) {{
                tocando = true;
                atualizarIconeMusica();
                tocarNotaSuave(0);
              }}
            }}).catch(function() {{
              if (automatico) {{
                armarDesbloqueioInteracao();
              }}
            }});
            return;
          }}
          if (!tocando) {{
            tocando = true;
            atualizarIconeMusica();
            tocarNotaSuave(0);
          }}
        }}

        function pausarReproducao() {{
          tocando = false;
          if (audioEl) {{
            audioEl.pause();
          }}
          if (loopTimer) {{
            clearTimeout(loopTimer);
            loopTimer = null;
          }}
          atualizarIconeMusica();
        }}

        function armarDesbloqueioInteracao() {{
          const desbloquear = function() {{
            document.removeEventListener("pointerdown", desbloquear);
            document.removeEventListener("keydown", desbloquear);
            if (!mutadoPeloUsuario && !tocando) {{
              iniciarReproducao(false);
            }}
          }};
          document.addEventListener("pointerdown", desbloquear, {{ once: true }});
          document.addEventListener("keydown", desbloquear, {{ once: true }});
        }}

        window.alternarMusicaNatal = function(cliqueManual) {{
          if (cliqueManual && tocando && !mutadoPeloUsuario) {{
            mutadoPeloUsuario = true;
            pausarReproducao();
          }} else {{
            mutadoPeloUsuario = false;
            iniciarReproducao(false);
          }}
        }};

        document.addEventListener("DOMContentLoaded", function() {{
          iniciarReproducao(true);
        }});
      }})();
    </script>
    """


def render_bloco_sorteio_dia6(nome_usuario: str, amigo_secreto: str | None, todos_nomes: list[str]) -> str:
    candidatos = [n for n in todos_nomes if n.lower() != nome_usuario.lower()]
    if not candidatos:
        candidatos = todos_nomes[:]

    alvo = amigo_secreto if amigo_secreto else (candidatos[0] if candidatos else nome_usuario)
    if alvo not in candidatos:
        candidatos.append(alvo)

    candidatos_json = []
    for pessoa in candidatos:
        candidatos_json.append({
            "nome": pessoa,
            "inicial": pessoa[:1].upper(),
            "foto": buscar_url_foto(pessoa),
        })

    alvo_foto = buscar_url_foto(alvo)
    alvo_inicial = alvo[:1].upper()

    dados_js = json.dumps(candidatos_json, ensure_ascii=False)
    alvo_js = json.dumps({
        "nome": alvo,
        "inicial": alvo_inicial,
        "foto": alvo_foto,
    }, ensure_ascii=False)

    return f"""
    <div class="sorteio-box" id="sorteioBox">
      <div class="sorteio-header">
        <span class="sorteio-tag">🎁 Sorteio do Amigo Secreto</span>
        <span class="sorteio-status" id="sorteioStatus">Pronto para sortear</span>
      </div>

      <div class="roleta-palco" id="roletaPalco">
        <div class="foto-moldura" id="fotoMoldura">
          <img id="roletaFoto" src="" alt="" style="display:none;" />
          <div class="avatar-fallback" id="roletaAvatar">?</div>
        </div>
        <div class="roleta-info">
          <div class="roleta-label" id="roletaLabel">Clique no botão para sortear</div>
          <div class="roleta-nome" id="roletaNome">...</div>
          <div class="revelacao-banner" id="revelacaoBanner" style="display:none;">
            ✨ Seu amigo secreto saiu!
          </div>
          <div class="confirmacao-conta" id="confirmacaoConta" style="display:none;">
            🔒 Amigo secreto garantido e salvo na sua conta
          </div>
        </div>
      </div>

      <div class="sorteio-acoes">
        <button type="button" class="btn-sorteio-principal" id="btnSortearUnico" onclick="executarSorteioUnico()">
          🎲 Sortear amigo secreto
        </button>
      </div>
    </div>

    <script>
      (function() {{
        const candidatos = {dados_js};
        const alvo = {alvo_js};
        let timerId = null;
        let somCtx = null;
        let sorteioIniciadoOuConcluido = false;

        function obterAudioCtx() {{
          const AudioContext = window.AudioContext || window.webkitAudioContext;
          if (!AudioContext) return null;
          if (!somCtx) {{
            somCtx = new AudioContext();
          }}
          if (somCtx.state === "suspended") {{
            somCtx.resume().catch(function() {{}});
          }}
          return somCtx;
        }}

        function tocarTickSorteio(passo, total) {{
          const ctx = obterAudioCtx();
          if (!ctx) return;
          const agora = ctx.currentTime;
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          const progresso = passo / total;
          osc.type = "sine";
          osc.frequency.setValueAtTime(520 + progresso * 340, agora);
          gain.gain.setValueAtTime(0.04, agora);
          gain.gain.exponentialRampToValueAtTime(0.0008, agora + 0.055);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(agora);
          osc.stop(agora + 0.06);
        }}

        function tocarFanfarraRevelacao() {{
          const ctx = obterAudioCtx();
          if (!ctx) return;
          const acorde = [523.25, 659.25, 783.99, 1046.5];
          acorde.forEach(function(freq, i) {{
            const agora = ctx.currentTime + i * 0.08;
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = "triangle";
            osc.frequency.setValueAtTime(freq, agora);
            gain.gain.setValueAtTime(0.06, agora);
            gain.gain.exponentialRampToValueAtTime(0.0008, agora + 0.35);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(agora);
            osc.stop(agora + 0.37);
          }});
        }}

        function aplicarPessoa(pessoa, emSuspense) {{
          const img = document.getElementById("roletaFoto");
          const avatar = document.getElementById("roletaAvatar");
          const nomeEl = document.getElementById("roletaNome");
          nomeEl.textContent = pessoa.nome;
          avatar.textContent = pessoa.inicial;

          if (pessoa.foto) {{
            img.src = pessoa.foto;
            img.alt = pessoa.nome;
            img.style.display = "block";
            avatar.style.display = "none";
            img.onerror = function() {{
              img.style.display = "none";
              avatar.style.display = "flex";
            }};
          }} else {{
            img.style.display = "none";
            avatar.style.display = "flex";
          }}

          const moldura = document.getElementById("fotoMoldura");
          if (emSuspense) {{
            moldura.classList.add("girando");
          }} else {{
            moldura.classList.remove("girando");
          }}
        }}

        window.executarSorteioUnico = function() {{
          if (sorteioIniciadoOuConcluido) return;
          sorteioIniciadoOuConcluido = true;
          obterAudioCtx();

          const btnEl = document.getElementById("btnSortearUnico");
          if (btnEl) {{
            btnEl.disabled = true;
            btnEl.classList.add("sorteado");
            btnEl.textContent = "Sorteando...";
          }}

          const statusEl = document.getElementById("sorteioStatus");
          const labelEl = document.getElementById("roletaLabel");
          const bannerEl = document.getElementById("revelacaoBanner");
          const confEl = document.getElementById("confirmacaoConta");
          const palcoEl = document.getElementById("roletaPalco");

          bannerEl.style.display = "none";
          if (confEl) confEl.style.display = "none";
          palcoEl.classList.remove("revelado");
          palcoEl.classList.add("tensao");
          statusEl.textContent = "Tensão no ar... sorteando!";
          labelEl.textContent = "Quem será que saiu?";

          const listaGiros = candidatos.length > 0 ? candidatos : [alvo];
          let passo = 0;
          const totalPassos = 26;

          function tick() {{
            const atual = listaGiros[passo % listaGiros.length];
            aplicarPessoa(atual, true);
            tocarTickSorteio(passo, totalPassos);
            passo += 1;

            if (passo < totalPassos) {{
              const atraso = passo < 14 ? 75 : (passo < 21 ? 130 : 210);
              if (passo === 15) {{
                statusEl.textContent = "Quase parando...";
              }}
              timerId = setTimeout(tick, atraso);
            }} else {{
              aplicarPessoa(alvo, false);
              palcoEl.classList.remove("tensao");
              palcoEl.classList.add("revelado");
              statusEl.textContent = "Sorteio concluído e salvo";
              labelEl.textContent = "Seu amigo secreto saiu:";
              bannerEl.style.display = "inline-flex";
              if (confEl) confEl.style.display = "inline-flex";
              tocarFanfarraRevelacao();
              if (btnEl) {{
                btnEl.textContent = "✓ Sorteio já realizado";
              }}
            }}
          }}

          tick();
        }};
      }})();
    </script>
    """


def render_bloco_memoria_dia2(todos_nomes: list[str]) -> str:
    pares_base = []
    nomes_usados = set()
    for nome in todos_nomes:
        chave = nome.strip().lower()
        if chave not in nomes_usados:
            nomes_usados.add(chave)
            pares_base.append({
                "id": f"pessoa-{chave}",
                "nome": nome,
                "inicial": nome[:1].upper(),
                "foto": buscar_url_foto(nome),
            })

    pares_base.append({
        "id": "extra-1",
        "nome": "Extra",
        "inicial": "★",
        "foto": buscar_url_extra1(),
    })

    cartas_duplicadas = []
    for item in pares_base:
        cartas_duplicadas.append({**item, "copia": 1})
        cartas_duplicadas.append({**item, "copia": 2})

    cartas_json = json.dumps(cartas_duplicadas, ensure_ascii=False)
    total_pares = len(pares_base)

    return f"""
    <div class="memoria-box" id="memoriaBox">
      <div class="memoria-header">
        <span class="memoria-tag">🃏 Jogo da Memória</span>
        <div class="memoria-stats">
          <span class="stat-pill" id="memoriaPares">Pares: 0/{total_pares}</span>
          <span class="stat-pill" id="memoriaJogadas">Jogadas: 0</span>
        </div>
      </div>

      <div class="memoria-status-msg" id="memoriaStatusMsg">
        Encontre os {total_pares} pares virando duas cartas por vez!
      </div>

      <div class="memoria-grid" id="memoriaGrid"></div>

      <div class="memoria-acoes">
        <button type="button" class="btn-memoria" onclick="iniciarMemoria()">
          🔄 Reiniciar jogo da memória
        </button>
      </div>
    </div>

    <script>
      (function() {{
        const baseCartas = {cartas_json};
        const totalPares = {total_pares};
        let viradas = [];
        let bloqueado = false;
        let paresAchados = 0;
        let jogadas = 0;

        function embaralhar(array) {{
          const copia = array.slice();
          for (let i = copia.length - 1; i > 0; i--) {{
            const j = Math.floor(Math.random() * (i + 1));
            const temp = copia[i];
            copia[i] = copia[j];
            copia[j] = temp;
          }}
          return copia;
        }}

        function atualizarPlacar() {{
          document.getElementById("memoriaPares").textContent = "Pares: " + paresAchados + "/" + totalPares;
          document.getElementById("memoriaJogadas").textContent = "Jogadas: " + jogadas;
        }}

        function aoClicarCarta(el, carta) {{
          if (bloqueado) return;
          if (el.classList.contains("virada") || el.classList.contains("combinada")) return;

          el.classList.add("virada");
          viradas.push({{ el: el, carta: carta }});

          if (viradas.length === 2) {{
            jogadas += 1;
            atualizarPlacar();
            const primeira = viradas[0];
            const segunda = viradas[1];
            viradas = [];

            if (primeira.carta.id === segunda.carta.id) {{
              primeira.el.classList.add("combinada");
              segunda.el.classList.add("combinada");
              paresAchados += 1;
              atualizarPlacar();

              if (paresAchados === totalPares) {{
                document.getElementById("memoriaStatusMsg").textContent =
                  "Mandou bem! Você achou todos os " + totalPares + " pares em " + jogadas + " jogadas!";
              }} else {{
                document.getElementById("memoriaStatusMsg").textContent =
                  "Par encontrado: " + primeira.carta.nome + "!";
              }}
            }} else {{
              bloqueado = true;
              setTimeout(function() {{
                primeira.el.classList.remove("virada");
                segunda.el.classList.remove("virada");
                bloqueado = false;
              }}, 850);
            }}
          }}
        }}

        window.iniciarMemoria = function() {{
          const grid = document.getElementById("memoriaGrid");
          if (!grid) return;
          grid.innerHTML = "";
          viradas = [];
          bloqueado = false;
          paresAchados = 0;
          jogadas = 0;
          atualizarPlacar();
          document.getElementById("memoriaStatusMsg").textContent =
            "Encontre os " + totalPares + " pares virando duas cartas por vez!";

          const baralho = embaralhar(baseCartas);
          baralho.forEach(function(carta, idx) {{
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "carta-memoria";
            btn.setAttribute("aria-label", "Carta " + (idx + 1));

            const verso = document.createElement("span");
            verso.className = "carta-verso";
            verso.textContent = "❄️";

            const frente = document.createElement("span");
            frente.className = "carta-frente";

            if (carta.foto) {{
              const img = document.createElement("img");
              img.src = carta.foto;
              img.alt = carta.nome;
              img.onerror = function() {{
                img.remove();
                const fb = document.createElement("span");
                fb.className = "carta-inicial";
                fb.textContent = carta.inicial;
                frente.prepend(fb);
              }};
              frente.appendChild(img);
            }} else {{
              const fb = document.createElement("span");
              fb.className = "carta-inicial";
              fb.textContent = carta.inicial;
              frente.appendChild(fb);
            }}

            const legenda = document.createElement("span");
            legenda.className = "carta-nome";
            legenda.textContent = carta.nome;
            frente.appendChild(legenda);

            btn.appendChild(verso);
            btn.appendChild(frente);
            btn.addEventListener("click", function() {{
              aoClicarCarta(btn, carta);
            }});
            grid.appendChild(btn);
          }});
        }};

        document.addEventListener("DOMContentLoaded", function() {{
          iniciarMemoria();
        }});
      }})();
    </script>
    """


BASE_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Natal da Casa da Cibele</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg-1: #061121;
      --bg-2: #0a2342;
      --snow-glow: rgba(186, 230, 253, 0.22);
      --card: rgba(11, 24, 44, 0.88);
      --card-border: rgba(186, 230, 253, 0.30);
      --inner: rgba(240, 249, 255, 0.055);
      --gold: #fbbf24;
      --ice: #bae6fd;
      --gold-soft: rgba(251, 191, 36, 0.16);
      --crimson: #e11d48;
      --crimson-hover: #be123c;
      --pine: #10b981;
      --text: #f0f9ff;
      --muted: #cbd5e1;
    }

    * { box-sizing: border-box; }

    body {
      font-family: 'Plus Jakarta Sans', system-ui, sans-serif;
      background:
        radial-gradient(circle at 20% 12%, rgba(125, 211, 252, 0.22), transparent 44%),
        radial-gradient(circle at 82% 18%, rgba(56, 189, 248, 0.16), transparent 46%),
        radial-gradient(circle at 50% 95%, rgba(224, 242, 254, 0.14), transparent 55%),
        linear-gradient(170deg, var(--bg-1), var(--bg-2));
      color: var(--text);
      margin: 0;
      padding: 28px 16px 145px 16px;
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: 100vh;
      position: relative;
      overflow-x: hidden;
    }

    body.tema-dia1 .box {
      border-color: rgba(251, 191, 36, 0.65);
      box-shadow: 0 28px 70px rgba(125, 211, 252, 0.14), 0 26px 65px rgba(0, 0, 0, 0.72);
    }

    body.tema-natal {
      background:
        radial-gradient(circle at 18% 14%, rgba(186, 230, 253, 0.24), transparent 45%),
        radial-gradient(circle at 82% 18%, rgba(251, 191, 36, 0.18), transparent 45%),
        radial-gradient(circle at 50% 90%, rgba(56, 189, 248, 0.22), transparent 55%),
        linear-gradient(170deg, #07162c, #0d2b4e);
    }

    body.tema-natal .box {
      border-color: rgba(251, 191, 36, 0.72);
      box-shadow: 0 0 42px rgba(186, 230, 253, 0.2), 0 26px 65px rgba(0, 0, 0, 0.75);
      animation: pulsoFestivo 3s infinite alternate ease-in-out;
    }

    @keyframes pulsoFestivo {
      0% { box-shadow: 0 0 26px rgba(186, 230, 253, 0.16), 0 26px 65px rgba(0, 0, 0, 0.72); }
      100% { box-shadow: 0 0 46px rgba(251, 191, 36, 0.28), 0 26px 65px rgba(0, 0, 0, 0.72); }
    }

    .cenario-natal {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 0;
      overflow: hidden;
    }

    .floco {
      position: absolute;
      top: -24px;
      color: rgba(224, 242, 254, 0.88);
      user-select: none;
      animation: cairNeve linear infinite;
      filter: drop-shadow(0 0 7px rgba(186, 230, 253, 0.55));
    }

    @keyframes cairNeve {
      0% { transform: translate3d(0, -24px, 0) rotate(0deg); opacity: 0; }
      10% { opacity: 0.92; }
      90% { opacity: 0.9; }
      100% { transform: translate3d(44px, 106vh, 0) rotate(240deg); opacity: 0; }
    }

    .luzes-topo {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      height: 28px;
      display: flex;
      justify-content: space-around;
      align-items: center;
      padding: 0 18px;
      pointer-events: none;
      z-index: 2;
      background: linear-gradient(180deg, rgba(2, 8, 20, 0.55), transparent);
    }

    .lampada {
      width: 9px;
      height: 12px;
      border-radius: 50%;
      animation: piscar 1.8s infinite alternate ease-in-out;
    }

    body.tema-natal .lampada {
      width: 11px;
      height: 14px;
      animation-duration: 0.75s;
    }

    .lampada:nth-child(3n+1) { background: #fbbf24; box-shadow: 0 0 10px #fbbf24; animation-delay: 0s; }
    .lampada:nth-child(3n+2) { background: #7dd3fc; box-shadow: 0 0 10px #7dd3fc; animation-delay: 0.5s; }
    .lampada:nth-child(3n)   { background: #34d399; box-shadow: 0 0 10px #34d399; animation-delay: 1s; }

    @keyframes piscar {
      0% { opacity: 0.45; transform: scale(0.92); }
      100% { opacity: 1; transform: scale(1.12); }
    }

    .arvores-rodape {
      position: fixed;
      left: 0;
      right: 0;
      bottom: 0;
      height: 155px;
      pointer-events: none;
      z-index: 0;
      opacity: 0.92;
    }

    .arvores-rodape svg {
      width: 100%;
      height: 100%;
      display: block;
    }

    .box {
      position: relative;
      z-index: 1;
      background: var(--card);
      backdrop-filter: blur(16px);
      border: 1px solid var(--card-border);
      border-radius: 22px;
      max-width: 540px;
      width: 100%;
      padding: 28px 24px;
      box-shadow: 0 26px 65px rgba(0, 0, 0, 0.68), inset 0 1px 0 rgba(224, 242, 254, 0.14);
    }

    .top-bar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 14px;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: rgba(125, 211, 252, 0.14);
      border: 1px solid rgba(186, 230, 253, 0.36);
      color: var(--ice);
      font-size: 0.74rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      padding: 5px 12px;
      border-radius: 999px;
      text-transform: uppercase;
    }

    .badge-anfitria {
      background: rgba(225, 29, 72, 0.18);
      border-color: rgba(251, 113, 133, 0.42);
      color: #fda4af;
    }

    .date-pill {
      font-size: 0.8rem;
      color: var(--muted);
      background: var(--inner);
      padding: 5px 11px;
      border-radius: 999px;
      border: 1px solid rgba(186, 230, 253, 0.14);
    }

    h1 {
      font-family: 'Fraunces', Georgia, serif;
      margin: 0 0 8px 0;
      font-size: 1.65rem;
      line-height: 1.2;
      color: #ffffff;
    }

    p.muted {
      color: var(--muted);
      font-size: 0.93rem;
      line-height: 1.5;
      margin: 0 0 16px 0;
    }

    .field-group { margin-bottom: 14px; }

    label {
      display: block;
      font-size: 0.82rem;
      font-weight: 600;
      color: var(--muted);
      margin-bottom: 6px;
    }

    input {
      width: 100%;
      padding: 13px 14px;
      border-radius: 12px;
      border: 1px solid rgba(186, 230, 253, 0.2);
      font-size: 0.98rem;
      font-family: inherit;
      background: rgba(5, 13, 27, 0.82);
      color: var(--text);
    }

    input:focus {
      outline: none;
      border-color: var(--ice);
      box-shadow: 0 0 0 3px rgba(125, 211, 252, 0.2);
    }

    button {
      width: 100%;
      padding: 13px 16px;
      margin-top: 6px;
      border-radius: 12px;
      border: none;
      font-size: 0.98rem;
      font-weight: 700;
      font-family: inherit;
      background: linear-gradient(135deg, var(--crimson), #b91c1c);
      color: #fff;
      cursor: pointer;
      box-shadow: 0 10px 24px rgba(225, 29, 72, 0.35);
      transition: transform 0.15s, background 0.2s;
    }

    button:hover {
      background: linear-gradient(135deg, var(--crimson-hover), #991b1b);
      transform: translateY(-1px);
    }

    .card-frase-wrap {
      margin-top: 14px;
      border-radius: 16px;
      background: linear-gradient(155deg, rgba(125, 211, 252, 0.14), rgba(251, 191, 36, 0.08));
      border: 1px solid rgba(186, 230, 253, 0.38);
      overflow: hidden;
      transition: border-color 0.2s, box-shadow 0.2s;
    }

    .card-frase-wrap:has(.card-frase-gatilho.aberto) {
      border-color: rgba(186, 230, 253, 0.72);
      box-shadow: 0 10px 26px rgba(125, 211, 252, 0.14);
    }

    .card-frase-gatilho {
      width: 100%;
      margin-top: 0;
      padding: 13px 15px;
      border-radius: 0;
      background: transparent;
      box-shadow: none;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      text-align: left;
      color: var(--text);
    }

    .card-frase-gatilho:hover {
      background: rgba(186, 230, 253, 0.1);
      transform: none;
    }

    .card-frase-gatilho.aberto {
      background: rgba(186, 230, 253, 0.08);
      border-bottom: 1px solid rgba(186, 230, 253, 0.22);
    }

    .card-frase-esq {
      display: flex;
      align-items: center;
      gap: 10px;
    }

    .card-frase-icone {
      font-size: 1.3rem;
      line-height: 1;
    }

    .card-frase-titulo {
      display: block;
      font-size: 0.9rem;
      font-weight: 700;
      color: var(--gold);
    }

    .card-frase-sub {
      display: block;
      font-size: 0.76rem;
      font-weight: 500;
      color: var(--muted);
    }

    .card-frase-acao {
      font-size: 0.78rem;
      font-weight: 700;
      color: #e0f2fe;
      background: rgba(2, 8, 20, 0.45);
      padding: 5px 10px;
      border-radius: 999px;
      border: 1px solid rgba(186, 230, 253, 0.35);
      white-space: nowrap;
    }

    .card-frase-conteudo {
      padding: 14px 15px 15px 15px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      animation: abrirCardSuave 0.22s ease-out;
    }

    .card-frase-conteudo[hidden] {
      display: none;
    }

    @keyframes abrirCardSuave {
      from { opacity: 0; transform: translateY(-4px); }
      to { opacity: 1; transform: translateY(0); }
    }

    .card-frase-texto {
      padding: 12px 14px;
      border-radius: 12px;
      background: rgba(5, 13, 27, 0.72);
      border: 1px solid rgba(186, 230, 253, 0.24);
      font-size: 0.92rem;
      line-height: 1.55;
      color: var(--text);
      font-style: italic;
    }

    .sete-erros-box {
      margin-top: 16px;
      padding: 16px;
      border-radius: 16px;
      background: linear-gradient(160deg, rgba(125, 211, 252, 0.12), rgba(16, 185, 129, 0.08));
      border: 1px solid rgba(186, 230, 253, 0.34);
    }

    .sete-erros-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 10px;
    }

    .sete-erros-acoes-topo {
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .btn-tela-cheia {
      width: auto;
      margin-top: 0;
      padding: 7px 12px;
      font-size: 0.8rem;
      border-radius: 999px;
      background: linear-gradient(135deg, #0284c7, #0369a1);
      border: 1px solid rgba(186, 230, 253, 0.55);
      color: #f0f9ff;
      box-shadow: 0 4px 12px rgba(2, 132, 199, 0.35);
    }

    .btn-tela-cheia:hover {
      background: linear-gradient(135deg, #0ea5e9, #0284c7);
    }

    .sete-erros-tag {
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--gold);
    }

    .sete-erros-msg {
      font-size: 0.86rem;
      color: #e0f2fe;
      margin-bottom: 12px;
      line-height: 1.4;
    }

    .sete-erros-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }

    @media (max-width: 500px) {
      .sete-erros-grid {
        grid-template-columns: 1fr;
      }
    }

    .painel-foto {
      background: rgba(5, 13, 27, 0.68);
      border: 1px solid rgba(186, 230, 253, 0.14);
      border-radius: 12px;
      padding: 8px;
    }

    .legenda-foto {
      font-size: 0.75rem;
      font-weight: 700;
      color: var(--muted);
      margin-bottom: 6px;
      text-align: center;
    }

    .painel-foto img {
      width: 100%;
      height: auto;
      border-radius: 8px;
      display: block;
    }

    .area-clique-erros {
      position: relative;
      cursor: crosshair;
      user-select: none;
    }

    .marcador-erro {
      position: absolute;
      transform: translate(-50%, -50%);
      width: 28px;
      height: 28px;
      border-radius: 999px;
      background: rgba(16, 185, 129, 0.32);
      border: 2px solid #34d399;
      box-shadow: 0 0 12px rgba(52, 211, 153, 0.8);
      color: #ecfdf5;
      font-size: 0.85rem;
      font-weight: 800;
      display: flex;
      align-items: center;
      justify-content: center;
      pointer-events: none;
    }

    .lista-achados {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 10px;
    }

    .chip-achado {
      font-size: 0.75rem;
      font-weight: 600;
      color: #a7f3d0;
      background: rgba(16, 185, 129, 0.16);
      border: 1px solid rgba(52, 211, 153, 0.35);
      padding: 4px 9px;
      border-radius: 999px;
    }

    .modal-sete-erros {
      display: none;
      position: fixed;
      inset: 0;
      width: 100vw;
      height: 100vh;
      z-index: 99999;
      background: rgba(4, 11, 22, 0.96);
      backdrop-filter: blur(10px);
      padding: 16px;
      flex-direction: column;
      align-items: center;
      justify-content: flex-start;
      overflow-y: auto;
    }

    .modal-sete-erros.aberto {
      display: flex;
    }

    .modal-sete-erros-topo {
      width: 100%;
      max-width: 820px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 8px;
    }

    .btn-fechar-modal {
      width: auto;
      margin-top: 0;
      padding: 8px 16px;
      font-size: 0.86rem;
      border-radius: 999px;
      background: linear-gradient(135deg, #e11d48, #be123c);
      box-shadow: 0 4px 12px rgba(225, 29, 72, 0.35);
    }

    .modal-sete-erros-msg {
      width: 100%;
      max-width: 820px;
      font-size: 0.9rem;
      color: #e0f2fe;
      margin-bottom: 10px;
      text-align: center;
    }

    .modal-foto-wrap {
      width: 100%;
      max-width: 820px;
    }

    .modal-foto-wrap img {
      width: 100%;
      height: auto;
      border-radius: 12px;
      border: 1px solid rgba(186, 230, 253, 0.45);
      display: block;
    }

    .vespera-box {
      margin-top: 16px;
      padding: 16px;
      border-radius: 16px;
      background: linear-gradient(145deg, rgba(125, 211, 252, 0.18), rgba(251, 191, 36, 0.14));
      border: 1px solid rgba(251, 191, 36, 0.55);
    }

    .vespera-badge {
      display: inline-block;
      font-size: 0.75rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: #e0f2fe;
      background: rgba(2, 8, 20, 0.45);
      padding: 4px 10px;
      border-radius: 999px;
      margin-bottom: 8px;
    }

    .vespera-titulo {
      font-family: 'Fraunces', Georgia, serif;
      font-size: 1.15rem;
      font-weight: 700;
      color: #ffffff;
      margin-bottom: 6px;
    }

    .vespera-texto {
      margin: 0;
      font-size: 0.88rem;
      line-height: 1.5;
      color: var(--text);
    }

    .caixinha-box {
      margin-top: 16px;
      padding: 16px;
      border-radius: 16px;
      background: linear-gradient(160deg, rgba(125, 211, 252, 0.12), rgba(225, 29, 72, 0.08));
      border: 1px solid rgba(186, 230, 253, 0.34);
    }

    .caixinha-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 6px;
    }

    .caixinha-tag {
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--gold);
    }

    .caixinha-meta {
      font-size: 0.75rem;
      color: var(--muted);
    }

    .caixinha-sub {
      font-size: 0.86rem;
      color: var(--muted);
      margin: 0 0 14px 0;
      line-height: 1.45;
    }

    .pergunta-card {
      margin-bottom: 12px;
      padding: 11px 12px;
      border-radius: 12px;
      background: rgba(5, 13, 27, 0.62);
      border: 1px solid rgba(186, 230, 253, 0.12);
    }

    .pergunta-card label {
      color: var(--text);
      font-size: 0.86rem;
      margin-bottom: 7px;
    }

    .pergunta-card input {
      padding: 10px 12px;
      font-size: 0.92rem;
    }

    .salvo-ok {
      margin-bottom: 12px;
      padding: 10px 12px;
      border-radius: 10px;
      background: rgba(16, 185, 129, 0.16);
      border: 1px solid rgba(52, 211, 153, 0.45);
      color: #a7f3d0;
      font-size: 0.86rem;
      font-weight: 600;
    }

    .btn-caixinha {
      margin-top: 4px;
      background: linear-gradient(135deg, #059669, #047857);
      box-shadow: 0 8px 20px rgba(5, 150, 105, 0.3);
    }

    .btn-caixinha:hover {
      background: linear-gradient(135deg, #047857, #065f46);
    }

    .natal-box {
      margin-top: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }

    .natal-cabecalho-secao {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
    }

    .natal-cabecalho-secao .natal-titulo {
      margin-bottom: 0;
    }

    .btn-musica-quadrado {
      width: 34px;
      height: 34px;
      min-width: 34px;
      margin-top: 0;
      padding: 0;
      border-radius: 8px;
      font-size: 0.95rem;
      line-height: 1;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background: rgba(240, 249, 255, 0.08);
      border: 1px solid rgba(186, 230, 253, 0.4);
      box-shadow: none;
    }

    .btn-musica-quadrado:hover {
      background: rgba(186, 230, 253, 0.2);
      transform: none;
    }

    .btn-musica-quadrado.ativo {
      background: rgba(16, 185, 129, 0.22);
      border-color: rgba(52, 211, 153, 0.65);
    }

    .natal-secao {
      padding: 15px;
      border-radius: 16px;
      background: rgba(5, 13, 27, 0.72);
      border: 1px solid rgba(186, 230, 253, 0.32);
    }

    .natal-titulo {
      font-size: 0.82rem;
      font-weight: 700;
      color: var(--gold);
      text-transform: uppercase;
      letter-spacing: 0.04em;
      margin-bottom: 10px;
    }

    .recado-item {
      padding: 9px 11px;
      border-radius: 10px;
      background: rgba(240, 249, 255, 0.06);
      border: 1px solid rgba(186, 230, 253, 0.12);
      font-size: 0.9rem;
      line-height: 1.45;
      margin-bottom: 8px;
    }

    .recado-item:last-child { margin-bottom: 0; }

    .recado-autor {
      font-weight: 700;
      color: #fde68a;
      margin-right: 4px;
    }

    .recado-vazio {
      font-size: 0.86rem;
      color: var(--muted);
    }

    .sorteio-box {
      margin-top: 16px;
      padding: 16px;
      border-radius: 16px;
      background: linear-gradient(160deg, rgba(225, 29, 72, 0.13), rgba(125, 211, 252, 0.1));
      border: 1px solid rgba(186, 230, 253, 0.34);
    }

    .sorteio-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 14px;
    }

    .sorteio-tag {
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--gold);
    }

    .sorteio-status {
      font-size: 0.78rem;
      color: #e0f2fe;
      background: rgba(2, 8, 20, 0.45);
      padding: 4px 10px;
      border-radius: 999px;
      border: 1px solid rgba(186, 230, 253, 0.25);
    }

    .roleta-palco {
      display: flex;
      align-items: center;
      gap: 16px;
      padding: 16px;
      border-radius: 14px;
      background: rgba(5, 13, 27, 0.72);
      border: 1px solid rgba(186, 230, 253, 0.14);
      transition: border-color 0.25s, box-shadow 0.25s;
    }

    .roleta-palco.tensao {
      border-color: rgba(251, 113, 133, 0.65);
      box-shadow: 0 0 26px rgba(225, 29, 72, 0.28);
      animation: tremerLeve 0.22s infinite alternate;
    }

    .roleta-palco.revelado {
      border-color: rgba(52, 211, 153, 0.65);
      box-shadow: 0 0 28px rgba(16, 185, 129, 0.24);
    }

    @keyframes tremerLeve {
      0% { transform: translateX(-1.5px); }
      100% { transform: translateX(1.5px); }
    }

    .foto-moldura {
      width: 86px;
      height: 86px;
      min-width: 86px;
      border-radius: 18px;
      overflow: hidden;
      border: 2px solid var(--gold);
      background: rgba(125, 211, 252, 0.12);
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 8px 20px rgba(0, 0, 0, 0.45);
    }

    .foto-moldura.girando {
      border-color: #fb7185;
      transform: scale(1.04);
    }

    .foto-moldura img {
      width: 100%;
      height: 100%;
      object-fit: cover;
    }

    .avatar-fallback {
      width: 100%;
      height: 100%;
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: 'Fraunces', Georgia, serif;
      font-size: 2rem;
      font-weight: 700;
      color: var(--gold);
      background: radial-gradient(circle at 30% 25%, rgba(225, 29, 72, 0.45), rgba(56, 189, 248, 0.25));
    }

    .roleta-info {
      flex: 1;
      min-width: 0;
    }

    .roleta-label {
      font-size: 0.82rem;
      color: var(--muted);
      margin-bottom: 4px;
    }

    .roleta-nome {
      font-family: 'Fraunces', Georgia, serif;
      font-size: 1.55rem;
      font-weight: 700;
      color: #ffffff;
      line-height: 1.15;
    }

    .revelacao-banner {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin-top: 8px;
      padding: 5px 11px;
      border-radius: 999px;
      background: rgba(16, 185, 129, 0.18);
      border: 1px solid rgba(52, 211, 153, 0.45);
      color: #a7f3d0;
      font-size: 0.8rem;
      font-weight: 700;
    }

    .confirmacao-conta {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin-top: 6px;
      padding: 4px 10px;
      border-radius: 999px;
      background: rgba(125, 211, 252, 0.14);
      border: 1px solid rgba(186, 230, 253, 0.38);
      color: #e0f2fe;
      font-size: 0.76rem;
      font-weight: 600;
    }

    .sorteio-acoes { margin-top: 12px; }

    .btn-sorteio-principal {
      width: 100%;
      margin-top: 0;
      padding: 12px 16px;
      font-size: 0.95rem;
      background: linear-gradient(135deg, #059669, #047857);
      box-shadow: 0 8px 20px rgba(5, 150, 105, 0.3);
    }

    .btn-sorteio-principal:hover:not(:disabled) {
      background: linear-gradient(135deg, #047857, #065f46);
    }

    .btn-sorteio-principal:disabled,
    .btn-sorteio-principal.sorteado {
      opacity: 0.65;
      cursor: not-allowed;
      transform: none;
      background: rgba(240, 249, 255, 0.1);
      color: #a7f3d0;
      border: 1px solid rgba(52, 211, 153, 0.35);
      box-shadow: none;
    }

    .memoria-box {
      margin-top: 16px;
      padding: 16px;
      border-radius: 16px;
      background: linear-gradient(160deg, rgba(125, 211, 252, 0.12), rgba(16, 185, 129, 0.08));
      border: 1px solid rgba(186, 230, 253, 0.32);
    }

    .memoria-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 10px;
    }

    .memoria-tag {
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--gold);
    }

    .memoria-stats {
      display: flex;
      gap: 6px;
    }

    .stat-pill {
      font-size: 0.76rem;
      font-weight: 600;
      color: var(--text);
      background: rgba(2, 8, 20, 0.45);
      padding: 4px 10px;
      border-radius: 999px;
      border: 1px solid rgba(186, 230, 253, 0.16);
    }

    .memoria-status-msg {
      font-size: 0.86rem;
      color: #e0f2fe;
      margin-bottom: 12px;
      line-height: 1.4;
    }

    .memoria-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 9px;
    }

    @media (max-width: 440px) {
      .memoria-grid {
        grid-template-columns: repeat(3, 1fr);
      }
    }

    .carta-memoria {
      margin: 0;
      padding: 6px;
      height: 104px;
      border-radius: 12px;
      border: 1px solid rgba(186, 230, 253, 0.28);
      background: linear-gradient(145deg, rgba(14, 116, 144, 0.34), rgba(12, 59, 44, 0.55));
      box-shadow: 0 6px 14px rgba(0, 0, 0, 0.35);
      display: flex;
      align-items: center;
      justify-content: center;
      position: relative;
      overflow: hidden;
    }

    .carta-memoria:hover {
      background: linear-gradient(145deg, rgba(2, 132, 199, 0.42), rgba(16, 185, 129, 0.45));
      transform: translateY(-2px);
    }

    .carta-verso {
      font-size: 1.55rem;
      line-height: 1;
    }

    .carta-frente {
      display: none;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 4px;
      width: 100%;
      height: 100%;
    }

    .carta-memoria.virada,
    .carta-memoria.combinada {
      background: rgba(5, 13, 27, 0.92);
      border-color: rgba(186, 230, 253, 0.65);
    }

    .carta-memoria.combinada {
      border-color: rgba(52, 211, 153, 0.8);
      box-shadow: 0 0 14px rgba(16, 185, 129, 0.25);
    }

    .carta-memoria.virada .carta-verso,
    .carta-memoria.combinada .carta-verso {
      display: none;
    }

    .carta-memoria.virada .carta-frente,
    .carta-memoria.combinada .carta-frente {
      display: flex;
    }

    .carta-frente img {
      width: 56px;
      height: 56px;
      border-radius: 10px;
      object-fit: cover;
      border: 1px solid rgba(186, 230, 253, 0.45);
    }

    .carta-inicial {
      width: 56px;
      height: 56px;
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: 'Fraunces', Georgia, serif;
      font-size: 1.35rem;
      font-weight: 700;
      color: var(--gold);
      background: rgba(125, 211, 252, 0.14);
      border: 1px solid rgba(186, 230, 253, 0.35);
    }

    .carta-nome {
      font-size: 0.72rem;
      font-weight: 700;
      color: var(--text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 100%;
    }

    .memoria-acoes { margin-top: 12px; }

    .btn-memoria {
      padding: 10px 14px;
      font-size: 0.86rem;
      background: rgba(240, 249, 255, 0.08);
      border: 1px solid rgba(186, 230, 253, 0.32);
      box-shadow: none;
    }

    .btn-memoria:hover { background: rgba(186, 230, 253, 0.18); }

    .card-msg {
      margin-top: 16px;
      background: linear-gradient(180deg, rgba(240, 249, 255, 0.07), rgba(125, 211, 252, 0.03));
      border: 1px solid rgba(186, 230, 253, 0.25);
      border-left: 4px solid var(--gold);
      padding: 16px 18px;
      border-radius: 14px;
      white-space: pre-line;
      line-height: 1.62;
      font-size: 0.96rem;
      color: var(--text);
    }

    body.tema-dia1 .card-msg {
      border-color: rgba(251, 191, 36, 0.55);
      border-left-color: #fb7185;
      background: linear-gradient(160deg, rgba(125, 211, 252, 0.12), rgba(225, 29, 72, 0.08));
    }

    body.tema-natal .card-msg {
      border-color: rgba(251, 191, 36, 0.65);
      border-left-color: #34d399;
      background: linear-gradient(160deg, rgba(125, 211, 252, 0.14), rgba(16, 185, 129, 0.1));
    }

    .aviso-volte {
      margin-top: 14px;
      padding: 12px 14px;
      background: rgba(16, 185, 129, 0.13);
      border: 1px solid rgba(16, 185, 129, 0.32);
      color: #a7f3d0;
      border-radius: 12px;
      font-size: 0.88rem;
      text-align: center;
      font-weight: 500;
    }

    .nav-links {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-top: 18px;
      padding-top: 14px;
      border-top: 1px solid rgba(186, 230, 253, 0.12);
      font-size: 0.88rem;
      color: var(--muted);
    }

    a {
      color: var(--gold);
      text-decoration: none;
      font-weight: 600;
    }

    a:hover { text-decoration: underline; }
  </style>
</head>
<body class="{{ classe_body | default('') }}">
  <div class="luzes-topo" aria-hidden="true">
    <span class="lampada"></span><span class="lampada"></span><span class="lampada"></span>
    <span class="lampada"></span><span class="lampada"></span><span class="lampada"></span>
    <span class="lampada"></span><span class="lampada"></span><span class="lampada"></span>
    <span class="lampada"></span><span class="lampada"></span><span class="lampada"></span>
  </div>

  <div class="cenario-natal" id="cenarioNeve" aria-hidden="true"></div>

  <div class="arvores-rodape" aria-hidden="true">
    <svg viewBox="0 0 1440 180" preserveAspectRatio="none">
      <path d="M0,148 Q360,124 720,146 T1440,138 L1440,180 L0,180 Z" fill="rgba(224, 242, 254, 0.24)" />
      <g fill="#083344">
        <polygon points="35,152 66,76 97,152" />
        <polygon points="41,124 66,58 91,124" />
        <polygon points="105,152 140,56 175,152" />
        <polygon points="112,120 140,36 168,120" />
        <polygon points="220,154 248,86 276,154" />
        <polygon points="370,154 396,94 422,154" />
        <polygon points="560,154 588,82 616,154" />
        <polygon points="850,154 878,84 906,154" />
        <polygon points="1030,154 1058,92 1086,154" />
        <polygon points="1165,152 1198,60 1231,152" />
        <polygon points="1172,122 1198,40 1224,122" />
        <polygon points="1285,154 1316,74 1347,154" />
        <polygon points="1355,154 1384,88 1413,154" />
      </g>
      <g>
        <circle cx="132" cy="96" r="3.5" fill="#fbbf24" />
        <circle cx="148" cy="112" r="3.5" fill="#7dd3fc" />
        <circle cx="140" cy="64" r="3.5" fill="#34d399" />
        <circle cx="1192" cy="94" r="3.5" fill="#fbbf24" />
        <circle cx="1208" cy="110" r="3.5" fill="#7dd3fc" />
        <circle cx="1312" cy="108" r="3.5" fill="#fbbf24" />
      </g>
    </svg>
  </div>

  <div class="box">{{ conteudo | safe }}</div>

  <script>
    (function() {
      const container = document.getElementById("cenarioNeve");
      if (!container) return;
      const ehNatal = document.body.classList.contains("tema-natal");
      const totalFlocos = ehNatal ? 68 : 48;
      for (let i = 0; i < totalFlocos; i++) {
        const floco = document.createElement("div");
        floco.className = "floco";
        floco.textContent = ehNatal ? (i % 5 === 0 ? "✨" : (i % 2 === 0 ? "❄" : "•")) : (i % 2 === 0 ? "❄" : "•");
        floco.style.left = ((i * 2.9 + (i % 7) * 1.7) % 100) + "%";
        floco.style.fontSize = (9 + (i % 4) * 4) + "px";
        floco.style.animationDuration = ((ehNatal ? 5 : 6.5) + (i % 6) * 1.4) + "s";
        floco.style.animationDelay = ((i * 0.45) % 7) + "s";
        container.appendChild(floco);
      }
    })();
  </script>
</body>
</html>
"""

init_db()


@app.route("/", methods=["GET", "POST"])
def index():
    db = get_db()
    erro = ""
    if request.method == "POST":
        login = request.form.get("login", "").strip()
        senha = request.form.get("senha", "")
        if not login or not senha:
            erro = "Preencha seu ID e sua senha."
        else:
            user = db.execute(
                "SELECT id, senha_hash FROM usuarios WHERE LOWER(login) = LOWER(?)",
                (login,),
            ).fetchone()
            if user and check_password_hash(user["senha_hash"], senha):
                session["user_id"] = user["id"]
                return redirect(url_for("painel"))
            erro = "ID ou senha inválidos."

    if session.get("user_id"):
        return redirect(url_for("painel"))

    html = f"""
    <div class="top-bar">
      <div class="badge">❄️ Natal da Casa da Cibele</div>
      <div class="date-pill">24/12/2026</div>
    </div>
    <h1>Convocação Oficial</h1>
    <p class="muted">Entre com o ID e a senha que você recebeu por e-mail para acompanhar a contagem regressiva da família.</p>
    <form method="post">
      <div class="field-group">
        <label for="login">ID de acesso</label>
        <input id="login" type="text" name="login" placeholder="Ex.: biel.natal" required />
      </div>
      <div class="field-group">
        <label for="senha">Senha</label>
        <input id="senha" type="password" name="senha" placeholder="Sua senha recebida por e-mail" required />
      </div>
      <button type="submit">Entrar no Portal</button>
    </form>
    {"<div class='erro'>" + html_lib.escape(erro) + "</div>" if erro else ""}
    """
    return render_template_string(BASE_HTML, conteudo=html)


def upsert_registro_usuario(db: ConexaoBanco, tabela: str, user_id: int, colunas: list[str], valores: list[str]):
    agora_str = agora_br().strftime("%H:%M")
    todas_cols = ["usuario_id"] + colunas + ["atualizado_em"]
    placeholders = ", ".join(["?"] * len(todas_cols))
    updates = ", ".join([f"{c} = excluded.{c}" for c in colunas + ["atualizado_em"]])
    db.execute(
        f"""
        INSERT INTO {tabela} ({', '.join(todas_cols)})
        VALUES ({placeholders})
        ON CONFLICT(usuario_id) DO UPDATE SET
            {updates}
        """,
        tuple([user_id] + valores + [agora_str]),
    )


def salvar_por_pessoa(db: ConexaoBanco, autor_id: int, tabela: str, todos_nomes: list[str], nome_usuario: str):
    demais = [n for n in todos_nomes if n.lower() != nome_usuario.lower()]
    agora_str = agora_br().strftime("%H:%M")
    for pessoa in demais:
        chave_form = f"alvo_{pessoa}"
        texto = request.form.get(chave_form, "").strip()
        db.execute(
            f"""
            INSERT INTO {tabela} (autor_id, alvo_nome, texto, atualizado_em)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(autor_id, alvo_nome) DO UPDATE SET
                texto = excluded.texto,
                atualizado_em = excluded.atualizado_em
            """,
            (autor_id, pessoa, texto, agora_str),
        )
    db.commit()


@app.route("/painel", methods=["GET", "POST"])
def painel():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("index"))
    db = get_db()
    sortear_se_possivel(db)
    user = db.execute(
        "SELECT id, nome, eh_anfitria, amigo_secreto FROM usuarios WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not user:
        session.clear()
        return redirect(url_for("index"))

    todos = [r["nome"] for r in db.execute("SELECT nome FROM usuarios ORDER BY id").fetchall()]
    salvo_sucesso = False

    if request.method == "POST":
        acao = request.form.get("acao", "")
        if acao == "salvar_dia4":
            p1 = request.form.get("p1", "").strip()
            p2 = request.form.get("p2", "").strip()
            p3 = request.form.get("p3", "").strip()
            p4 = request.form.get("p4", "").strip()
            upsert_registro_usuario(db, "respostas_dia4", user_id, ["p1", "p2", "p3", "p4"], [p1, p2, p3, p4])
            db.commit()
            salvo_sucesso = True
        elif acao == "salvar_qualidades_dia5":
            salvar_por_pessoa(db, user_id, "qualidades_dia5", todos, user["nome"])
            salvo_sucesso = True
        elif acao == "salvar_ideia_dia3":
            ideia_txt = request.form.get("ideia_natal", "").strip()
            upsert_registro_usuario(db, "ideias_natal_dia3", user_id, ["ideia"], [ideia_txt])
            db.commit()
            salvo_sucesso = True

    data_contagem = data_atual_contagem()
    restantes_real = (DATA_NATAL - data_contagem).days

    dia_param = request.args.get("dia", "").strip()
    if dia_param.isdigit():
        dia_solicitado = int(dia_param)
        if restantes_real > 7:
            restantes = restantes_real
        else:
            restantes = max(min(dia_solicitado, 7), restantes_real)
    else:
        restantes = restantes_real

    is_anfitria = bool(user["eh_anfitria"])
    mensagem = montar_mensagem(restantes, user["nome"], user["amigo_secreto"], todos)
    card_frase_html = render_card_frase_dia(restantes)

    bloco_interativo = ""
    classe_body = ""
    if restantes == 7:
        bloco_interativo = render_bloco_sete_erros()
    elif restantes == 6:
        bloco_interativo = render_bloco_sorteio_dia6(user["nome"], user["amigo_secreto"], todos)
    elif restantes == 5:
        bloco_interativo = render_bloco_pessoas_dia(
            db,
            user_id,
            todos,
            user["nome"],
            tabela="qualidades_dia5",
            acao_nome="salvar_qualidades_dia5",
            tag_texto="🌟 Qualidades da Família — Dia 5",
            sub_texto="Escreva uma qualidade boa sobre cada pessoa. No Natal cada um vê o que escreveram sobre si.",
            placeholder_texto="Escreva uma qualidade...",
            btn_texto="💾 Salvar qualidades",
            salvo_sucesso=salvo_sucesso,
        )
    elif restantes == 4:
        bloco_interativo = render_bloco_caixinha_dia4(db, user_id, salvo_sucesso)
    elif restantes == 3:
        bloco_interativo = render_bloco_dia3_ideia_natal(db, user_id, salvo_sucesso)
    elif restantes == 2:
        bloco_interativo = render_bloco_memoria_dia2(todos)
    elif restantes == 1:
        classe_body = "tema-dia1"
        bloco_interativo = render_bloco_dia1_vespera()
    elif restantes <= 0:
        classe_body = "tema-natal"
        bloco_interativo = render_bloco_natal_recebidos(db, user["nome"])

    subtitulo = "👑 Anfitriã Oficial" if is_anfitria else "🎄 Família"
    badge_extra = " badge-anfitria" if is_anfitria else ""
    rotulo_dia = f"Faltam {max(restantes, 0)}d"

    html = f"""
    <div class="top-bar">
      <div class="badge{badge_extra}">{subtitulo} • {rotulo_dia}</div>
      <div class="date-pill">{data_contagem.strftime('%d/%m/%Y')} • Virada 07h</div>
    </div>
    <h1>Olá, {html_lib.escape(user['nome'])}!</h1>
    <p class="muted">Atualização automática diária às 7h — apenas o capítulo do dia está liberado.</p>
    <div class="card-msg">{html_lib.escape(mensagem)}</div>
    {card_frase_html}
    {bloco_interativo}
    <div class="aviso-volte">Volte amanhã no site para saber o próximo!</div>
    <div class="nav-links">
      <span>Família reunida: {len(todos)}/5</span>
      <a href="{url_for('sair')}">Sair</a>
    </div>
    """
    return render_template_string(BASE_HTML, conteudo=html, classe_body=classe_body)


@app.route("/sair")
def sair():
    session.clear()
    return redirect(url_for("index"))


if __name__ == "__main__":
    debug_ativo = os.environ.get("FLASK_DEBUG", "1").strip() not in ("0", "false", "False")
    app.run(host="0.0.0.0", port=5000, debug=debug_ativo)