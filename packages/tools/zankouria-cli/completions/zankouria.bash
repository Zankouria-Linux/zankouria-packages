_complete_zankouria() {
  local cur="${COMP_WORDS[COMP_CWORD]}"
  if [[ ${COMP_CWORD} -eq 1 ]]; then
    COMPREPLY=( $(compgen -W "info system doctor gpu repo welcome profile" -- "$cur") )
  elif [[ ${COMP_WORDS[1]} == "profile" && ${COMP_CWORD} -eq 2 ]]; then
    COMPREPLY=( $(compgen -W "list show check plan install installed" -- "$cur") )
  fi
}
complete -F _complete_zankouria zankouria
