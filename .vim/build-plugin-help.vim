let s:help_root = $DOTFILES_VIM_HELP

try
  for [s:name, s:plugin] in items(g:plugs)
    let s:docs = glob(s:plugin.dir . 'doc/*.??[tx]', 0, 1)
    let s:dest = s:help_root . '/' . s:name . '/doc'
    for s:old_doc in glob(s:dest . '/*', 0, 1)
      if delete(s:old_doc) != 0
        throw 'Cannot remove generated Vim help file: ' . s:old_doc
      endif
    endfor
    if empty(s:docs) || filereadable(s:plugin.dir . 'doc/tags')
      continue
    endif
    call mkdir(s:dest, 'p')
    for s:doc in s:docs
      call writefile(readfile(s:doc, 'b'), s:dest . '/' . fnamemodify(s:doc, ':t'), 'b')
    endfor
    execute 'helptags' fnameescape(s:dest)
  endfor
catch
  call writefile([v:exception], '/dev/stderr', 'a')
  cquit
endtry
