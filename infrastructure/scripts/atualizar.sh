#!/usr/bin/env bash
# Atualiza a produção para o commit deste clone, ou volta à versão anterior.
#
#   bash infrastructure/scripts/atualizar.sh                 atualiza
#   bash infrastructure/scripts/atualizar.sh --conferir      só as verificações e o build
#   bash infrastructure/scripts/atualizar.sh --reverter      volta à versão anterior
#
# Opções: --arena-fechada  hoje não há jogo: ignora só o horário de funcionamento,
#                          só nesta execução; vale para qualquer das três ações
#         --mesmo-em-uso   somente com --reverter: não espera pedidos nem gravação
#
# Execute no clone separado, nunca na pasta de produção. Tudo que pode falhar sem parar o
# site acontece antes; depois da parada, qualquer falha devolve a versão anterior e religa.
# A cópia do banco é a exceção: exige o armazenamento só para ela, e o gravador o segura
# durante todo o horário de funcionamento, mesmo sem câmera. É feita logo depois da parada.
# O banco nunca é restaurado: isso apagaria pedidos e pagamentos recentes.
set -euo pipefail
novo=$(cd "$(dirname "$0")/../.." && pwd -P)
producao=${REJOGADA_PRODUCAO:-/home/arena/Documents/arena-replay}
registro=${REJOGADA_REGISTRO:-$HOME/rejogada-implantacoes}
unidades=(arena-api.service arena-admin.service arena-recorder.service arena-maintenance.service)
# Substituídos pelo perfil versionado. Lidos depois dele, um valor antigo prevaleceria.
aposentados=(40-video-optimization.conf 45-export-queue.conf)
dropins=/etc/systemd/system/arena-api.service.d
acao=atualizar; fechada=(); em_uso=
for opcao in "$@"; do
    case $opcao in
        --conferir) acao=conferir ;;
        --reverter) acao=reverter ;;
        --arena-fechada) fechada=(--arena-fechada) ;;
        --mesmo-em-uso) em_uso=1 ;;
        *) echo "Opção desconhecida: $opcao" >&2; exit 2 ;;
    esac
done
erro() { echo "ERRO: $*" >&2; exit 1; }
passo() { printf '\n== %s\n' "$*"; }

[[ $(id -un) == arena ]] || erro 'execute com o usuário arena, sem sudo.'
[[ -d $producao/storage && -x $producao/.venv/bin/python ]] || erro "instalação não encontrada em $producao."
[[ $novo != "$(cd "$producao" && pwd -P)" ]] || erro 'execute a partir do clone separado, não da pasta de produção.'
[[ -x $novo/.venv/bin/python ]] || erro 'prepare o clone antes: uv sync --frozen'
mkdir -p "$registro"; chmod 700 "$registro"
exec 9>"$registro/.em-andamento"
flock -n 9 || erro 'outra atualização está em andamento.'

sem_uso() { "$novo/.venv/bin/python" "$novo/infrastructure/benchmarks/verificar-ocioso.py" --storage "$producao/storage" "${fechada[@]}" >/dev/null; }

# Quando só o horário impede, diz como autorizar. Nunca autoriza sozinho.
recusar() {
    if [[ ${#fechada[@]} == 0 ]]; then
        fechada=(--arena-fechada)
        ! sem_uso 2>/dev/null || erro 'só o horário de funcionamento impede. Se a arena não abre hoje, repita o mesmo comando com --arena-fechada.'
    fi
    erro "$1"
}

# A API responde, a página abre e os quatro serviços seguem ativos depois de alguns segundos.
saudavel() {
    local tentativa unidade caminho
    for tentativa in $(seq 1 "${REJOGADA_TENTATIVAS:-60}"); do
        curl -fsS --max-time 5 -o /dev/null http://127.0.0.1:8000/api/health 2>/dev/null && break
        [[ $tentativa -lt ${REJOGADA_TENTATIVAS:-60} ]] || { echo 'A API não respondeu.' >&2; return 1; }
        sleep 2
    done
    sleep "${REJOGADA_ESTABILIDADE:-15}"
    for caminho in /api/health /api/courts /api/checkout/config /; do
        curl -fsS --max-time 10 -o /dev/null "http://127.0.0.1:8000$caminho" || { echo "Sem resposta em $caminho." >&2; return 1; }
    done
    for unidade in "${unidades[@]}"; do
        systemctl is-active --quiet "$unidade" || { echo "$unidade não está ativa." >&2; return 1; }
    done
}

# Usada na falha e no comando --reverter. Cada linha é tentada mesmo se a anterior falhar.
reverter() {
    local guardado=$1 anterior
    anterior=$(cat "$guardado/versao-anterior")
    passo "Voltando à versão $anterior"
    sudo systemctl stop arena-replay.target "${unidades[@]}"
    git -C "$producao" switch --quiet --detach "$anterior" || return 1
    rm -rf "$producao/frontend/dist" && cp -a "$guardado/dist" "$producao/frontend/dist" || return 1
    sudo cp -a "$(cat "$guardado/configuracao")/systemd/." /etc/systemd/system/ || return 1
    sudo systemctl daemon-reload
    sudo systemctl reset-failed "${unidades[@]}" 2>/dev/null
    sudo systemctl start arena-replay.target || return 1
    saudavel
}

if [[ $acao == reverter ]]; then
    [[ -L $registro/ultima ]] || erro 'nenhuma atualização registrada.'
    [[ -n $em_uso ]] || sem_uso || recusar 'há uso em andamento. Em emergência, acrescente --mesmo-em-uso.'
    reverter "$registro/ultima" || erro "a versão anterior não ficou saudável. Veja: sudo journalctl -u arena-api -n 100"
    echo "Versão anterior em funcionamento: $(git -C "$producao" rev-parse HEAD). O banco foi mantido."
    exit 0
fi

passo '1. Versões'
[[ -z $(git -C "$novo" status --porcelain --untracked-files=no) ]] || erro 'o clone tem alterações locais.'
[[ -z $(git -C "$producao" status --porcelain --untracked-files=no) ]] || erro 'a produção tem alterações locais; nada foi tocado.'
commit=$(git -C "$novo" rev-parse HEAD); anterior=$(git -C "$producao" rev-parse HEAD)
echo "em produção: $anterior"; echo "nova:        $commit"
[[ $commit != "$anterior" ]] || erro 'a produção já está neste commit.'
cmp -s "$novo/uv.lock" "$producao/uv.lock" || erro 'esta versão muda dependências do Python; atualize-as antes, com um plano próprio.'

passo '2. Compilar a página e testar o código novo, com o site no ar'
(cd "$novo/frontend" && npm ci --no-fund --no-audit && npm run build) >"$registro/build.log" 2>&1 || erro "build falhou; veja $registro/build.log"
ensaio=$(mktemp -d); trap 'rm -rf "$ensaio"' EXIT
(
    cd "$novo"; set -a; . infrastructure/systemd/homologada.env; set +a
    "$novo/.venv/bin/python" -I - "$novo" "$producao/storage" "$ensaio" <<'PY'
"""New code against a copy of the real database and, apart, starting with the real profile."""
from contextlib import closing
import sqlite3, sys
from pathlib import Path
new, storage, work = map(Path, sys.argv[1:])
sys.path.insert(0, str(new))
from backend.orders import OrderStore
from backend.pilot_server import create_pilot_app
copy = work / 'copia' / 'orders.sqlite3'
copy.parent.mkdir()
with closing(sqlite3.connect((storage / 'database' / 'orders.sqlite3').as_uri() + '?mode=ro', uri=True)) as source, closing(sqlite3.connect(copy)) as target:
    source.backup(target)
    before = source.execute('SELECT COUNT(*) FROM orders').fetchone()
with OrderStore(copy).connection() as db:
    if tuple(db.execute('SELECT COUNT(*) FROM orders').fetchone()) != before or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
        sys.exit('O banco não abriu por inteiro na versão nova.')
create_pilot_app(new / 'frontend' / 'dist', work / 'vazio')
print(f'{before[0]} pedidos lidos em uma cópia do banco; a aplicação foi montada com o perfil homologado.')
PY
) || erro 'o código novo não passou no ensaio; nada foi parado.'
rm -rf "$ensaio"

passo '3. A arena está sem uso?'
sem_uso || recusar 'tente quando não houver gravação nem pedido aberto.'
[[ ${#fechada[@]} == 0 ]] || echo 'Arena fechada hoje, por declaração do operador: horário ignorado só nesta execução.'
echo 'sim'
[[ $acao != conferir ]] || { printf '\nTudo certo. Nada foi alterado na produção.\n'; exit 0; }

passo '4. Guardar a versão atual e a configuração'
sudo -v
# A parada pode esperar um envio terminar; a senha não pode vencer no meio.
( while sleep 50; do kill -0 $$ 2>/dev/null && sudo -n -v 2>/dev/null || exit 0; done ) 9>&- >/dev/null 2>&1 &
marca=$(date +%Y%m%d-%H%M%S); guardado=$registro/$marca; configuracao=/etc/arena-replay-anterior/$marca
mkdir "$guardado"; echo "$anterior" >"$guardado/versao-anterior"; echo "$configuracao" >"$guardado/configuracao"
cp -a "$producao/frontend/dist" "$guardado/dist"
# Só root lê: há credenciais em /etc/arena-replay e talvez nos drop-ins.
sudo install -d -m 0700 /etc/arena-replay-anterior "$configuracao" "$configuracao/systemd"
sudo cp -a /etc/arena-replay "$configuracao/arena-replay"
for item in arena-replay.target "${unidades[@]}" arena-api.service.d arena-admin.service.d arena-recorder.service.d arena-maintenance.service.d; do
    if sudo test -e "/etc/systemd/system/$item"; then sudo cp -a "/etc/systemd/system/$item" "$configuracao/systemd/"; fi
done
git -C "$producao" fetch --quiet "$novo" HEAD

concluido=
ao_sair() {
    [[ -z $concluido ]] || return 0
    trap '' INT TERM HUP
    set +e
    echo 'A atualização não terminou.' >&2
    if reverter "$guardado"; then
        printf '\nREVERTIDO: a versão anterior voltou a funcionar (%s). Nenhum pedido foi perdido.\n' "$anterior" >&2
    else
        printf '\nATENÇÃO: a versão anterior também não respondeu. Veja: sudo journalctl -u arena-api -n 100\n' >&2
    fi
    exit 1
}
passo '5. Copiar o banco e trocar a versão (site fora do ar a partir daqui)'
sem_uso || recusar 'a arena entrou em uso; nada foi parado.'
trap ao_sair EXIT; trap 'exit 1' INT TERM HUP
sudo systemctl stop arena-replay.target "${unidades[@]}"
(cd "$producao" && .venv/bin/python -m recorder.backup --create) || erro 'cópia do banco falhou; a versão não foi trocada.'
ln -sfn "$guardado" "$registro/ultima"
git -C "$producao" switch --quiet --detach "$commit"
rm -rf "$producao/frontend/dist"; cp -a "$novo/frontend/dist" "$producao/frontend/dist"
bash "$producao/infrastructure/scripts/install-pilot-services.sh" >/dev/null
for nome in "${aposentados[@]}"; do sudo rm -f "$dropins/$nome"; done
sudo systemctl daemon-reload
sudo systemctl start arena-replay.target

passo '6. Conferir'
saudavel
concluido=1
if ! (cd "$producao" && .venv/bin/python infrastructure/scripts/verificar-configuracao.py); then
    printf '\nATENÇÃO: há valor diferente do perfil homologado. Normal só se for uma escolha sua em local.env.\n'
fi
case $(curl -fsS --max-time 5 http://127.0.0.1:8000/api/checkout/config 2>/dev/null | tr -d ' ') in
    *'"pix_accept_new":true'*) echo 'Novas cobranças reais: LIBERADAS' ;;
    *'"pix_accept_new":false'*) echo 'Novas cobranças reais: bloqueadas' ;;
    *) echo 'Pix de produção desligado' ;;
esac
printf '\nATUALIZADO para %s. Para voltar: bash infrastructure/scripts/atualizar.sh --reverter\n' "$commit"
