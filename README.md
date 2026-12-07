# Infraestrutura de TI: Redes e Servidores

Repositório de **Iniciação Científica** dedicado ao estudo e à prática de infraestrutura de TI, com foco na configuração de redes, administração de servidores Linux e automação de tarefas por meio de scripts.

## Objetivos

- Estudar os fundamentos de redes de computadores (endereçamento IP, sub-redes, VLANs, roteamento, DNS, DHCP).
- Configurar e administrar servidores Linux (Fedora e Ubuntu).
- Desenvolver scripts para inventário, monitoramento e diagnóstico de servidores.
- Documentar procedimentos e boas práticas de forma reproduzível.

## Estrutura do repositório

```
.
├── scripts/          # Scripts de automação e diagnóstico
│   └── server_info.py
├── docs/             # Documentação, tutoriais e relatórios
├── configs/          # Exemplos de arquivos de configuração (rede, serviços)
└── README.md
```

## Scripts

### `server_info.py`

Gera um relatório completo do servidor, compatível com **Fedora** e **Ubuntu**, usando apenas a biblioteca padrão do Python 3.6+.

Informações coletadas:

| Categoria | Detalhes |
|---|---|
| Sistema operacional | Distribuição, kernel, arquitetura, físico ou virtual |
| Tempo ligado | Uptime em dias e data do último boot |
| Processadores | Modelo, processadores físicos, núcleos e threads |
| Memória | Total, usada, disponível, swap e pentes instalados* |
| Discos | Quantidade, tamanho, tipo (HDD/SSD/NVMe), partições e uso |
| RAID | Software (mdadm, LVM, ZFS, Btrfs) e controladoras de hardware |
| Desempenho | Carga, uso de CPU e memória, I/O por disco, temperaturas |

\* Requer execução como root.

**Uso:**

```bash
# Relatório completo em texto
sudo python3 scripts/server_info.py

# Incluir benchmark rápido de CPU e disco
sudo python3 scripts/server_info.py --bench

# Saída em JSON salva em arquivo
python3 scripts/server_info.py --json -o inventario.json
```

**Opções:**

| Opção | Descrição |
|---|---|
| `--json` | Saída em formato JSON |
| `--bench` | Executa benchmark de CPU e leitura/escrita em disco |
| `--bench-path` | Diretório usado no teste de disco (padrão: `/tmp`) |
| `--bench-size` | Tamanho do teste de disco em MiB (padrão: 256) |
| `--interval` | Segundos de amostragem de CPU e I/O (padrão: 2) |
| `-o`, `--output` | Salva o relatório em arquivo |

**Dependências opcionais** (usadas automaticamente se instaladas):

- `lsblk`, `lscpu`: informações de discos e CPU (já presentes na maioria das distribuições)
- `dmidecode`: detalhes dos pentes de memória
- `smartmontools`: saúde dos discos (SMART)
- `mdadm`, `lvm2`: RAID por software
- `storcli`, `perccli`, `ssacli` ou `arcconf`: nível de RAID em controladoras de hardware

Instalação das dependências opcionais:

```bash
# Fedora
sudo dnf install dmidecode smartmontools mdadm lvm2 pciutils

# Ubuntu
sudo apt install dmidecode smartmontools mdadm lvm2 pciutils
```

## Requisitos

- Linux (testado em Ubuntu; compatível com Fedora, RHEL e Debian)
- Python 3.6 ou superior

## Como contribuir

1. Faça um fork do repositório.
2. Crie uma branch para sua alteração: `git checkout -b minha-alteracao`
3. Faça commit das mudanças: `git commit -m "Descrição da alteração"`
4. Envie para o seu fork: `git push origin minha-alteracao`
5. Abra um Pull Request.

## Autor

Projeto desenvolvido no âmbito de Iniciação Científica.

- **Aluno(a):** _nome_
- **Orientador(a):** _nome_
- **Instituição:** _instituição_

## Licença

Este projeto está sob a licença MIT. Consulte o arquivo `LICENSE` para mais detalhes.
