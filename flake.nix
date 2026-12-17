{
  description = "Pinned Vim and Zsh plugin sources";

  inputs = {
    vim-plug = { url = "github:junegunn/vim-plug/master"; flake = false; };
    molokai = { url = "github:tomasr/molokai/master"; flake = false; };
    ctrlp = { url = "github:ctrlpvim/ctrlp.vim/master"; flake = false; };
    ctrlp-ghq = { url = "github:mattn/ctrlp-ghq/master"; flake = false; };
    vim-ref = { url = "github:thinca/vim-ref/master"; flake = false; };
    vim-fugitive = { url = "github:tpope/vim-fugitive/master"; flake = false; };
    vimdoc-ja = { url = "github:vim-jp/vimdoc-ja/master"; flake = false; };
    vim-rooter = { url = "github:airblade/vim-rooter/master"; flake = false; };
    sonictemplate-vim = { url = "github:mattn/sonictemplate-vim/master"; flake = false; };
    open-browser = { url = "github:tyru/open-browser.vim/master"; flake = false; };
    vim-dirvish = { url = "github:justinmk/vim-dirvish/master"; flake = false; };
    lightline = { url = "github:itchyny/lightline.vim/master"; flake = false; };
    ghpr-blame = { url = "github:rhysd/ghpr-blame.vim/master"; flake = false; };
    asyncomplete = { url = "github:prabirshrestha/asyncomplete.vim/master"; flake = false; };
    asyncomplete-lsp = { url = "github:prabirshrestha/asyncomplete-lsp.vim/master"; flake = false; };
    vim-lsp = { url = "github:prabirshrestha/vim-lsp/master"; flake = false; };
    vim-lsp-settings = { url = "github:mattn/vim-lsp-settings/master"; flake = false; };
    vim-ref-godoc = { url = "github:obcat/vim-ref-godoc/main"; flake = false; };
    ctrlp-matchfuzzy = { url = "github:mattn/ctrlp-matchfuzzy/master"; flake = false; };
    copilot = { url = "github:github/copilot.vim/release"; flake = false; };
    vim-jsx-pretty = { url = "github:maxmellon/vim-jsx-pretty/master"; flake = false; };
    vim-styled-components = { url = "github:styled-components/vim-styled-components/main"; flake = false; };
    golang-template = { url = "github:ddollar/golang-template.vim/master"; flake = false; };

    zplug = { url = "github:zplug/zplug/main"; flake = false; };
    cdd = { url = "github:m4i/cdd/master"; flake = false; };
    zsh-async = { url = "github:mafredri/zsh-async/main"; flake = false; };
    zsh-syntax-highlighting = { url = "github:zsh-users/zsh-syntax-highlighting/master"; flake = false; };
    zsh-autosuggestions = { url = "github:zsh-users/zsh-autosuggestions/master"; flake = false; };
    zsh-completions = { url = "github:zsh-users/zsh-completions/master"; flake = false; };
    zsh-256color = { url = "github:chrissicool/zsh-256color/master"; flake = false; };
  };

  outputs = inputs:
    let
      vimPlugins = [
        "molokai"
        "ctrlp"
        "ctrlp-ghq"
        "vim-ref"
        "vim-fugitive"
        "vimdoc-ja"
        "vim-rooter"
        "sonictemplate-vim"
        "open-browser"
        "vim-dirvish"
        "lightline"
        "ghpr-blame"
        "asyncomplete"
        "asyncomplete-lsp"
        "vim-lsp"
        "vim-lsp-settings"
        "vim-ref-godoc"
        "ctrlp-matchfuzzy"
        "copilot"
        "vim-jsx-pretty"
        "vim-styled-components"
        "golang-template"
      ];
    in
    {
      # Store files retain references to their plugin sources without a build or nixpkgs.
      vimConfig = builtins.toFile "dotfiles-plugins.vim" (''
        source ${inputs.vim-plug}/plug.vim
        call plug#begin('~/.vim/plugged')
      '' + builtins.concatStringsSep "\n" (map (name:
        "Plug '${inputs.${name}}', { 'as': '${name}' }"
      ) vimPlugins) + "\ncall plug#end()\n");

      zshConfig = builtins.toFile "dotfiles-plugins.zsh" ''
        export ZPLUG_HOME="''${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles/zplug"
        export ZPLUG_LOADFILE=/dev/null
        source '${inputs.zplug}/init.zsh' || return
        zplug '${inputs.cdd}', from:local, use:cdd
        zplug '${inputs.zsh-async}', from:local
        zplug '${inputs.zsh-autosuggestions}', from:local
        zplug '${inputs.zsh-completions}', from:local
        zplug '${inputs.zsh-256color}', from:local
        zplug "$HOME/.zsh/my-completions", from:local, use:"*"
        zplug '${inputs.zsh-syntax-highlighting}', from:local, defer:2
      '';
    };
}
