set encoding=utf-8
scriptencoding utf-8

unlet! skip_default_vim
source $VIMRUNTIME/defaults.vim

set ambiwidth=double

"改行コード
set fileformats=unix,dos,mac

"------------------------
" 基本設定
"------------------------

"色設定
syntax on
colorscheme molokai
set t_Co=256
highlight Comment ctermfg=102
highlight Visual  ctermbg=236

"タブの設定
set softtabstop=-1
set shiftwidth=4
set tabstop=4
set expandtab
set autoindent

"検索
set ignorecase
set smartcase
set hlsearch

"コマンドラインの高さ
set cmdheight=1

"タブバー常に表示
set showtabline=2

"タブ文字可視化
set list
set listchars=tab:>\ 

set noswapfile
set nobackup
set autoread
set backupcopy=yes

"ステータスラインの表示設定
set laststatus=2

"exモードの補完
set wildmenu
set wildmode=list:longest,full

"windwowの高さ、幅
"set winheight=100
set winwidth=78

" 下に開く
set splitbelow

set helplang=ja
set foldmethod=manual
set vb t_vb=

set completeopt=menuone,noinsert,noselect,popup

" set clipboard=unnamedplus
set clipboard+=unnamed
set clipboard+=autoselect

" 補完表示時のEnterで改行をしない
inoremap <expr><CR>  pumvisible() ? "<C-y>" : "<CR>"
inoremap <expr><C-n> pumvisible() ? "<Down>" : "<C-n>"
inoremap <expr><C-p> pumvisible() ? "<Up>" : "<C-p>"

let g:lsp_diagnostics_enabled = 1
let g:lsp_diagnostics_signs_enabled = 1
let g:lsp_diagnostics_echo_cursor = 1
let g:lsp_text_edit_enabled = 1
" let g:lsp_inlay_hints_enabled = 1
let g:asyncomplete_auto_completeopt = 0
let g:asyncomplete_popup_delay = 200
let g:asyncomplete_auto_popup = 1

function! s:on_lsp_buffer_enabled() abort
  setlocal omnifunc=lsp#complete
  setlocal tagfunc=lsp#tagfunc
  setlocal signcolumn=yes
  nmap <buffer> <silent> gd :LspDefinition<CR>
  nmap <buffer> <silent> <C-]> :LspDefinition<CR>
  nmap <buffer> <silent> <f2> :LspRename<CR>
  nmap <buffer> <silent> <Leader>d :LspTypeDefinition<CR>
  nmap <buffer> <silent> <Leader>r :LspReferences<CR>
  nmap <buffer> <silent> <Leader>i :LspImplementation<CR>
endfunction

let g:lsp_settings = {
\  "css-languageserver": {
\    "workspace_config": {
\      "scss": {
\        "validate": v:false
\      }
\    }
\  },
\  "efm-langserver": {
\    "disabled": v:false
\  }
\}

"-----------------------
" autocmd
"------------------------
augroup MyAutoCmd
  au!
  " 全角・行末スペース
  highlight WhitespaceEOL ctermbg=red guibg=red
  au BufRead,BufNew,WinEnter * match WhitespaceEOL /\(\%u3000\|\s\+$\)/

  au FileType go setlocal sw=4 noexpandtab ts=4
  au BufNewFile,BufReadPost *.mt,*.tt,*.tx set filetype=html
  au BufNewFile,BufReadPost *.psgi,*.t,cpanfile,Daikufile set filetype=perl
  au BufNewFile,BufReadPost *.ru set filetype=ruby
  au BufNewFile,BufReadPost Dockerfile set filetype=dockerfile
  au BufNewFile,BufReadPost Capfile* set filetype=ruby
  au BufNewFile,BufReadPost *.graphqls set filetype=graphql
  au BufNewfile,BufReadPost *.tmpl set filetype=gotmpl

  au FileType ruby,typescript,typescriptreact setlocal sw=2 expandtab ts=2
  au FileType perl set isfname-=- isfname-=/ isfname-=+
  au FileType html setlocal path+=;/
  au BufNewFile *.pm set ft=perl | call sonictemplate#apply('package', 'n')
  au BufWritePre *.ts,*.tsx,*.go call execute('LspDocumentFormatSync --server=efm-langserver')
  au BufNewFile *.pl 0r $HOME/.vim/template/perl-script.txt
  au BufNewFile *.t  0r $HOME/.vim/template/perl-test.txt
  au CmdwinEnter * call s:init_cmdwin()
  au QuickFixCmdPost make if len(getqflist()) != 0 | copen | endif
  au QuickFixCmdPost *grep* cwindow
  au User DirvishEnter let b:dirvish.showhidden = 1
  au FileType dirvish call FugitiveDetect(@%)
  au BufRead,BufNewFile nginx/*.conf set ft=nginx
  au User lsp_buffer_enabled call s:on_lsp_buffer_enabled()
  au BufReadCmd *.srcjar call zip#Browse(expand("<amatch>"))
augroup END

set virtualedit+=block

"------------------------
" キーバインド
"------------------------
"; to :
nnoremap ; :

"単語検索
nnoremap * g*
nnoremap # g#

"タブ切り替え
nnoremap <C-Tab> gt
nnoremap <C-S-Tab> gT
nmap <C-t> :<C-u>tabnew %:h<cr>

" 現在のタブを右へ移動
nnoremap <Tab>n :<C-u>MyTabMoveRight<CR>
" 現在のタブを左へ移動
nnoremap <Tab>p :<C-u>MyTabMoveLeft<CR>
command! -count=1 MyTabMoveRight call MyTabMove(<count>)
command! -count=1 MyTabMoveLeft  call MyTabMove(-<count>)
function! MyTabMove(c)
  let current = tabpagenr()
  let max = tabpagenr('$')
  let target = a:c > 1       ? current + a:c - line('.') :
             \ a:c == 1      ? current :
             \ a:c == -1     ? current - 2 :
             \ a:c < -1      ? current + a:c + line('.') - 2 : 0
  let target = target >= max ? target % max :
             \ target < 0    ? target + max :
             \ target
  execute ':tabmove ' . target
endfunction

"ビジュアルモードで選択して検索
vnoremap * "zy:let @/ = @z<CR>n

"ビジュアルモードで選択して置換。とりあえず/だけエスケープしとく
vnoremap <C-s> "zy:%s/<C-r>=escape(@z,'/')<CR>/

"入力モードで削除
inoremap <C-d> <Del>
inoremap <C-h> <BackSpace>

"コマンドモードでペースト
cnoremap <C-y> <C-r>"

"文字コード変更して再読み込み
nnoremap <silent> eu :<C-u>e ++enc=utf-8<CR>
nnoremap <silent> ee :<C-u>e ++enc=euc-jp<CR>
nnoremap <silent> es :<C-u>e ++enc=cp932<CR>

"pasteモードトグル
nnoremap <Space>tp :<C-u>set paste!<CR>

"スクロール
nnoremap <C-e> <C-e>j
nnoremap <C-y> <C-y>k
nnoremap <C-u> <C-u>zz
nnoremap <C-d> <C-d>zz

"折り返しもカーソル移動
nnoremap j gj
nnoremap k gk

" <C-u>とかのundo
inoremap <C-u>  <C-g>u<C-u>
inoremap <C-w>  <C-g>u<C-w>

" onmi補完 Ctrl+Space
imap <Nul> <C-x><C-o>

map gf <C-w>gf

"------------------------
" プラグインの設定
"------------------------

"http://hail2u.net/blog/software/support-slash-started-relative-url-in-vim-gf.html
set includeexpr=substitute(v:fname,'^\\/','','')

" local設定ファイル
let local_vimrc = $HOME."/.vimrc.local"
if (filereadable(local_vimrc))
    execute "source " . local_vimrc
endif

" clipboard
nnoremap <Space>p :call system("pbcopy", @")<CR>
nnoremap <Space>v :r !pbpaste<CR>

" command履歴
cnoremap <C-p> <Up>
cnoremap <C-n> <Down>

" command line window cf. http://vim-jp.org/vim-users-jp/2010/07/14/Hack-161.html
nnoremap <sid>(command-line-enter) q:
xnoremap <sid>(command-line-enter) q:
nnoremap <sid>(command-line-norange) q:<C-u>

function! s:init_cmdwin()
  nnoremap <buffer> q :<C-u>quit<CR>
  nnoremap <buffer> <TAB> :<C-u>quit<CR>
  inoremap <buffer><expr><CR> pumvisible() ? "\<C-y>\<CR>" : "\<CR>"
  inoremap <buffer><expr><C-h> pumvisible() ? "\<C-y>\<C-h>" : "\<C-h>"
  inoremap <buffer><expr><BS> pumvisible() ? "\<C-y>\<C-h>" : "\<C-h>"

  " Completion.
  inoremap <buffer><expr><TAB>  pumvisible() ? "\<C-n>" : "\<TAB>"

  startinsert!
endfunction

if has('conceal')
  set conceallevel=1 concealcursor=
endif

" json
let g:vim_json_conceal = 0

" open-browser
let g:netrw_nogx = 1 " disable netrw's gx mapping.
nmap gx <Plug>(openbrowser-smart-search)
vmap gx <Plug>(openbrowser-smart-search)

let g:ctrlp_match_func = { 'match' : 'ctrlp_matchfuzzy#matcher' }
" to install files do `go install github.com/mattn/files@latest`
let g:ctrlp_user_command = ['.git', 'cd %s && git ls-files -co --exclude-standard', 'files -a %s']
let g:ctrlp_use_caching=0

command! -nargs=? CtrlPGrep call s:ctrlp_grep(<f-args>)

function! s:ctrlp_grep(...)
  let l:pat = ""
  if a:0 >= 1
    let pat = a:1
  else
    let pat = input('pattern?: ')
  endif

  if pat != ""
    execute 'silent grep! ' . escape('-e ' . shellescape(pat, 1) . ' -- ' . shellescape(getcwd(), 1), '|')
    if len(getqflist()) > 0
      CtrlPQuickfix
      cclose
    else
      echo 'no matches found'
    endif
    redraw!
  endif
endfunction

let g:ctrlp_map = '<Nop>'
noremap <silent> <C-p>    :<c-u>CtrlP<cr>
noremap <silent> <Space>g :<c-u>CtrlPGrep<cr>
noremap <silent> <Space>m :<c-u>CtrlPMixed<cr>
noremap <silent> <Space>h :<c-u>CtrlPGhq<cr>
let g:ctrlp_ghq_default_action = 'e'
let g:ctrlp_ghq_cache_enabled = 1

if executable('rg')
  set grepprg=rg\ --vimgrep\ --no-heading\ --smart-case
  set grepformat=%f:%l:%c:%m,%f:%l:%m
endif

let g:lightline = {
  \ 'component_function': {
  \   'filename': 'LightlineFilename',
  \ }
  \ }

function! LightlineFilename()
  let root = FugitiveWorkTree()
  let path = expand('%:p')
  if !empty(root) && stridx(path, root . '/') == 0
    return path[len(root)+1:]
  endif
  return expand('%')
endfunction

let g:ref_godoc_cmd = 'go doc -all'

let g:rustfmt_autosave = 1
let g:rustfmt_emit_files = 1

packadd editorconfig

" vim-plug
call plug#begin('~/.vim/plugged')

" The trailing comment tells Renovate which branch to track.
Plug 'ctrlpvim/ctrlp.vim', { 'commit': '0065942ef13ce28293e2b26cb622d035da050b44' } " master
Plug 'mattn/ctrlp-ghq', { 'commit': '39411f9c912a26d2f137e1671f02c066e9ddab42' } " master
Plug 'thinca/vim-ref', { 'commit': 'c452d2ce084a972c5af03827519aada799fd0b06' } " master
Plug 'tpope/vim-fugitive', { 'commit': '3b753cf8c6a4dcde6edee8827d464ba9b8c4a6f0' } " master
Plug 'vim-jp/vimdoc-ja', { 'commit': '23bb2bcc8b4fdb90c126a01967fc29e22b516bbd' } " master
Plug 'airblade/vim-rooter', { 'commit': '51402fb77c4d6ae94994e37dc7ca13bec8f4afcc' } " master
Plug 'mattn/sonictemplate-vim', { 'commit': '050450414ca69885df7c26936821d74678ff4904' } " master
Plug 'tyru/open-browser.vim', { 'commit': '7d4c1d8198e889d513a030b5a83faa07606bac27' } " master
Plug 'justinmk/vim-dirvish', { 'commit': 'a92cb792b0246e757c5c1e86acee054d670a206d' } " master
Plug 'itchyny/lightline.vim', { 'commit': '255f61db1a4cc36ee11eb479261d6bc471ed0819' } " master
Plug 'rhysd/ghpr-blame.vim', { 'commit': '594888ca0b0bdf8b859ced0413b765113942cf2e' } " master
Plug 'prabirshrestha/asyncomplete.vim', { 'commit': '17b654a87a834d4e835fb7467e562b4421ad9310' } " master
Plug 'prabirshrestha/asyncomplete-lsp.vim', { 'commit': '7cf65e7661a6047f02bd1848ad30581d040896e5' } " master
Plug 'prabirshrestha/vim-lsp', { 'commit': 'faded7c4f3715556864db4d52c95696eaa88d07f' } " master
Plug 'mattn/vim-lsp-settings', { 'commit': '84209397f6d47b2939ec1192202591e779b0165a' } " master
Plug 'obcat/vim-ref-godoc', { 'commit': '388408dc61641fa2e006dd26a7e48874b17dc8ad' } " main
Plug 'mattn/ctrlp-matchfuzzy', { 'commit': 'b4fe157bfbc6c5dd23870ba1f865739c4482e651' } " master
Plug 'github/copilot.vim', { 'commit': 'a12fd5672110c8aa7e3c8419e28c96943ca179be' } " release
Plug 'maxmellon/vim-jsx-pretty', { 'commit': '6989f1663cc03d7da72b5ef1c03f87e6ddb70b41' } " master
Plug 'styled-components/vim-styled-components', { 'commit': '75e178916fc3e61385350933a23055927f5f60b7' } " main
Plug 'ddollar/golang-template.vim', { 'commit': 'c1397ada5c7436fc9a7552114125c8632ba26f60' } " master

call plug#end()
command! -nargs=0 -bar PlugUpgrade
  \ echohl WarningMsg
  \ | echomsg 'PlugUpgrade is disabled. Run `make bootstrap` in the dotfiles repository to apply the pinned vim-plug version.'
  \ | echohl None

filetype plugin indent on
