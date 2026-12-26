{ config, pkgs, lib, ... }:

{
  direnv = {
    enable = true;
    nix-direnv.enable = true;
  };

  nh = {
    enable = true;
    # Use the checkout so `nh os switch` picks up uncommitted edits.
    flake = "${config.home.homeDirectory}/dotfiles/nixos-config";
  };

  zsh = {
    enable = true;
    autocd = false;
    autosuggestion.enable = true;
    syntaxHighlighting.enable = true;
    plugins = [
      {
        name = "powerlevel10k";
        src = pkgs.zsh-powerlevel10k;
        file = "share/zsh-powerlevel10k/powerlevel10k.zsh-theme";
      }
      {
        name = "powerlevel10k-config";
        src = lib.cleanSource ./config;
        file = "p10k.zsh";
      }
    ];

    initContent = ''
      if [[ -f /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh ]]; then
        . /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh
        . /nix/var/nix/profiles/default/etc/profile.d/nix.sh
      fi

      export PATH=$HOME/.pnpm-packages/bin:$HOME/.pnpm-packages:$PATH
      export PATH=$HOME/.npm-packages/bin:$HOME/bin:$PATH
      export PATH=$HOME/.local/share/bin:$PATH

      export HISTIGNORE="pwd:ls:cd"

      export ALTERNATE_EDITOR=""
      export EDITOR="vim"
      export VISUAL="vim"

      shell() {
          nix-shell '<nixpkgs>' -A "$1"
      }

      # open (or create) a digital-garden log entry by topic fragment.
      log() {
        local dir="$HOME/digital-garden/content/posts"
        [ -d "$dir" ] || { echo "no garden checkout at $dir"; return 1; }
        if [ -z "$1" ]; then
          ''${EDITOR:-vim} "$dir"
          return
        fi
        local matches=$(find "$dir" -name '*.mdx' | grep -i -- "$1")
        local count=$(printf '%s' "$matches" | grep -c .)
        if [ "$count" -eq 1 ]; then
          ''${EDITOR:-vim} "$matches"
        elif [ "$count" -gt 1 ]; then
          local f
          select f in ''${=matches}; do
            [ -n "$f" ] && ''${EDITOR:-vim} "$f"
            break
          done
        else
          local slug=$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+|-+$//g')
          local file="$dir/$slug.mdx"
          printf -- '---\ntitle: "%s"\ndate: "%s"\nstage: sighted\n---\n\n' "$1" "$(date +%F)" > "$file"
          ''${EDITOR:-vim} "$file"
        fi
      }

      alias diff=difft

      alias ls="eza --group --icons";
      alias ll="eza -la --group --git --icons";
      alias la="eza -a --group --icons";
      alias lt="eza -T --level=2 --git-ignore --icons";
      alias tree="eza -T --icons";
      alias ncat="notion-cat";
      alias tmux0="tmux a -t 0";
      alias tmux-reset="tmux kill-server 2>/dev/null; rm -rf ~/.cache/tmux/resurrect/*; tmux";
    '';
  };

  zoxide.enable = true;

  # Home Manager loads atuin's hook after fzf's, so atuin owns Ctrl-R and Up.
  atuin.enable = true;

  fzf = {
    enable = true;
    # Ctrl-T and Alt-C should respect .gitignore.
    defaultCommand = "fd --type f --hidden --exclude .git";
    changeDirWidgetCommand = "fd --type d --hidden --exclude .git";
  };

  git = {
    enable = true;
    ignores = [ "*.swp" ];
    lfs = {
      enable = true;
    };
    settings = {
      user.name = "0xEljh";
      user.email = if pkgs.stdenv.hostPlatform.isLinux then "elijah@0xeljh.com" else "elijahng96@gmail.com";
      init.defaultBranch = "main";
      core = {
        editor = "vim";
        autocrlf = "input";
      };
      pull.rebase = true;
      rebase.autoStash = true;
      diff.external = "${pkgs.difftastic}/bin/difft";
      pager.diff = "";
      pager.show = "";
    } // lib.optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
      credential.helper = "${pkgs.gh}/bin/gh auth git-credential";
    };
  };

  # Lazygit builds its own diff commands and ignores Git's diff.external.
  lazygit = {
    enable = true;
    settings.git.pagers = [
      {
        colorArg = "always";
        externalDiffCommand = "difft --color=always";
      }
    ];
  };

  vim = {
    enable = true;
    plugins = with pkgs.vimPlugins; [ vim-airline vim-airline-themes vim-startify vim-tmux-navigator ];
    settings = { ignorecase = true; };
    extraConfig = ''
      set number
      set history=1000
      set nocompatible
      set modelines=0
      set encoding=utf-8
      set scrolloff=3
      set showmode
      set showcmd
      set hidden
      set wildmenu
      set wildmode=list:longest
      set cursorline
      set ttyfast
      set nowrap
      set ruler
      set backspace=indent,eol,start
      set laststatus=2
      set clipboard=autoselect

      set nobackup
      set nowritebackup
      set noswapfile
      set backupdir=~/.config/vim/backups
      set directory=~/.config/vim/swap

      set relativenumber

      set tabstop=8
      set shiftwidth=2
      set softtabstop=2
      set expandtab

      set incsearch
      set gdefault

      let mapleader=","
      let maplocalleader=" "

      :autocmd InsertEnter * set cul
      :autocmd InsertLeave * set nocul

      syntax on
      filetype on
      filetype plugin on
      filetype indent on

      nnoremap <Leader>, "+gP

      xnoremap <Leader>. "+y

      "" Move cursor by display lines when wrapping
      nnoremap j gj
      nnoremap k gk

      nnoremap <leader>q :q<cr>

      nnoremap <C-h> <C-w>h
      nnoremap <C-j> <C-w>j
      nnoremap <C-k> <C-w>k
      nnoremap <C-l> <C-w>l

      nnoremap Y y$

      nnoremap <tab> :bnext<cr>
      nnoremap <S-tab> :bprev<cr>

      " Use :w!! when a file opened without sudo needs root to write.
      cmap w!! w !sudo tee % >/dev/null

      let g:startify_lists = [
        \ { 'type': 'dir',       'header': ['   Current Directory '. getcwd()] },
        \ { 'type': 'sessions',  'header': ['   Sessions']       },
        \ { 'type': 'bookmarks', 'header': ['   Bookmarks']      }
        \ ]

      let g:startify_bookmarks = [
        \ '~/Projects',
        \ '~/Documents',
        \ ]

      let g:airline_theme='bubblegum'
      let g:airline_powerline_fonts = 1
      '';
     };

  alacritty = {
    enable = true;
    settings = {
      cursor = {
        style = "Block";
      };

      window = {
        opacity = 1.0;
        padding = {
          x = 24;
          y = 24;
        };
      };

      font = {
        normal = {
          family = "MesloLGS NF";
          style = "Regular";
        };
        size = lib.mkMerge [
          (lib.mkIf pkgs.stdenv.hostPlatform.isLinux 10)
          (lib.mkIf pkgs.stdenv.hostPlatform.isDarwin 14)
        ];
      };

      colors = {
        primary = {
          background = "0x1f2528";
          foreground = "0xc0c5ce";
        };

        normal = {
          black = "0x1f2528";
          red = "0xec5f67";
          green = "0x99c794";
          yellow = "0xfac863";
          blue = "0x6699cc";
          magenta = "0xc594c5";
          cyan = "0x5fb3b3";
          white = "0xc0c5ce";
        };

        bright = {
          black = "0x65737e";
          red = "0xec5f67";
          green = "0x99c794";
          yellow = "0xfac863";
          blue = "0x6699cc";
          magenta = "0xc594c5";
          cyan = "0x5fb3b3";
          white = "0xd8dee9";
        };
      };
    };
  };

  ssh = {
    enable = true;
    enableDefaultConfig = false;
    includes = lib.mkDefault [
      "${config.home.homeDirectory}/.ssh/config_external"
    ];
    settings = {
      "*" = {
        ServerAliveInterval = 60;
        ServerAliveCountMax = 30;
      };

    };
  };

  tmux = {
    enable = true;
    plugins = with pkgs.tmuxPlugins; [
      vim-tmux-navigator
      sensible
      yank
      prefix-highlight
      {
        plugin = power-theme;
        extraConfig = ''
           set -g @tmux_power_theme 'gold'
        '';
      }
      {
        plugin = resurrect; # Used by tmux-continuum

        # https://github.com/tmux-plugins/tmux-resurrect/issues/348
        extraConfig = ''
          set -g @resurrect-dir '$HOME/.cache/tmux/resurrect'
          set -g @resurrect-capture-pane-contents 'on'
          set -g @resurrect-pane-contents-area 'visible'
        '';
      }
      {
        plugin = continuum;
        extraConfig = ''
          set -g @continuum-restore 'on'
          set -g @continuum-save-interval '5' # minutes
        '';
      }
    ];
    terminal = "screen-256color";
    prefix = "C-x";
    escapeTime = 10;
    historyLimit = 50000;
    extraConfig = ''
      set -g focus-events on

      # Pass window titles through kitten ssh to the outer terminal.
      set -g allow-passthrough on

      set -g set-titles on
      set -g set-titles-string "#{session_name}:#{window_index}.#{pane_index} #{pane_current_command} #{pane_title} #{pane_current_path}"

      set -g prefix2 C-b

      set -g mouse on

      unbind '"'
      unbind %

      bind-key -T prefix C-b send-prefix -2

      bind-key x split-window -v
      bind-key v split-window -h

      bind-key -n M-k select-pane -U
      bind-key -n M-h select-pane -L
      bind-key -n M-j select-pane -D
      bind-key -n M-l select-pane -R

      # From https://github.com/christoomey/vim-tmux-navigator
      is_vim="ps -o state= -o comm= -t '#{pane_tty}' \
        | grep -iqE '^[^TXZ ]+ +(\\S+\\/)?g?(view|n?vim?x?)(diff)?$'"
      bind-key -n 'C-h' if-shell "$is_vim" 'send-keys C-h'  'select-pane -L'
      bind-key -n 'C-j' if-shell "$is_vim" 'send-keys C-j'  'select-pane -D'
      bind-key -n 'C-k' if-shell "$is_vim" 'send-keys C-k'  'select-pane -U'
      bind-key -n 'C-l' if-shell "$is_vim" 'send-keys C-l'  'select-pane -R'
      tmux_version='$(tmux -V | sed -En "s/^tmux ([0-9]+(.[0-9]+)?).*/\1/p")'
      if-shell -b '[ "$(echo "$tmux_version < 3.0" | bc)" = 1 ]' \
        "bind-key -n 'C-\\' if-shell \"$is_vim\" 'send-keys C-\\'  'select-pane -l'"
      if-shell -b '[ "$(echo "$tmux_version >= 3.0" | bc)" = 1 ]' \
        "bind-key -n 'C-\\' if-shell \"$is_vim\" 'send-keys C-\\\\'  'select-pane -l'"

      bind-key -T copy-mode-vi 'C-h' select-pane -L
      bind-key -T copy-mode-vi 'C-j' select-pane -D
      bind-key -T copy-mode-vi 'C-k' select-pane -U
      bind-key -T copy-mode-vi 'C-l' select-pane -R
      bind-key -T copy-mode-vi 'C-\\' select-pane -l

      # Enable extended keys (CSI u) support for shift+enter and other modified keys
      set -s extended-keys on
      set -s user-keys[0] "\x1b[13;2u"
      bind-key -n User0 send-keys Escape "[13;2u"

      set -g @yank_action 'copy-pipe-no-clear'

      bind -T copy-mode MouseDown1Pane select-pane \; send-keys -X clear-selection
      bind -T copy-mode-vi MouseDown1Pane select-pane \; send-keys -X clear-selection

      bind -T copy-mode DoubleClick1Pane select-pane \; send-keys -X select-word \; send-keys -X copy-pipe-no-clear
      bind -T copy-mode-vi DoubleClick1Pane select-pane \; send-keys -X select-word \; send-keys -X copy-pipe-no-clear
      bind -n DoubleClick1Pane select-pane \; copy-mode -M \; send-keys -X select-word \; send-keys -X copy-pipe-no-clear

      bind -T copy-mode TripleClick1Pane select-pane \; send-keys -X select-line \; send-keys -X copy-pipe-no-clear
      bind -T copy-mode-vi TripleClick1Pane select-pane \; send-keys -X select-line \; send-keys -X copy-pipe-no-clear
      bind -n TripleClick1Pane select-pane \; copy-mode -M \; send-keys -X select-line \; send-keys -X copy-pipe-no-clear

      bind-key M-r run-shell "rm -rf $HOME/.cache/tmux/resurrect/*" \; display-message "Resurrect data cleared"
      '';
    };

  kitty = {
    enable = true;

    font = {
      name = "MesloLGS NF";
      size = lib.mkDefault 14;
    };

    themeFile = "Catppuccin-Mocha";

    settings = {
      confirm_os_window_close = 0;
      enable_audio_bell       = "no";
      allow_remote_control    = "socket-only";     # let ssh sessions control parent kitty
      listen_on               = "unix:/tmp/mykitty";
      macos_option_as_alt     = "yes";
      scrollback_lines        = 10000;
      wheel_scroll_multiplier = 3.0;

      # ActivityWatch identifies foreground commands from the window title.
      shell_integration       = "enabled";

      allow_hyperlinks        = "yes";
      allow_cloning           = "ask";

      background_opacity      = "0.80";
      background_blur         = 40;        # macOS only
      hide_window_decorations = "titlebar-and-corners";
      window_padding_width    = 8;
      inactive_text_alpha     = "0.80";
      inactive_border_color   = "#1e1e2e";
      active_border_color     = "#cba6f7";

      tab_bar_edge            = "top";
      tab_bar_min_tabs        = 2;
      tab_title_template      = "{index}:{title}";
      active_tab_foreground   = "#1e1e2e";
      active_tab_background   = "#a6e3a1";
    };

    keybindings = {
      "cmd+shift+enter" = "new_os_window_with_cwd";
      "cmd+shift+t"     = "new_tab_with_cwd";

      # pane navigation (bsp-style, mirrors yabai bindings)
      "alt+h"           = "neighbor left";
      "alt+l"           = "neighbor right";
      "alt+k"           = "neighbor up";
      "alt+j"           = "neighbor down";

      "cmd+]"           = "next_tab";
      "cmd+["           = "previous_tab";

      "cmd+shift+c"     = "copy_to_clipboard";
      "cmd+shift+v"     = "paste_from_clipboard";

      # Literal CSI u keeps Shift+Enter distinct across SSH jumps.
      "shift+enter"     = "send_text all \\x1b[13;2u";
    };
  };
  
}
