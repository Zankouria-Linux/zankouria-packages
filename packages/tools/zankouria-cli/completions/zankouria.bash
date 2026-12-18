_complete_zankouria() {
  local cur prev
  cur="${COMP_WORDS[COMP_CWORD]}"
  prev="${COMP_WORDS[COMP_CWORD-1]}"
  local common_opts="--json --profiles-root --profiles-dir --state-dir --selection-file --include-optional --accept-mixed --accept-proprietary --help"
  case "$cur" in
    --*) COMPREPLY=( $(compgen -W "$common_opts" -- "$cur") ); return 0 ;;
  esac
  if [[ ${COMP_CWORD} -eq 1 ]]; then
    COMPREPLY=( $(compgen -W "info system doctor gpu repo welcome profile" -- "$cur") )
  elif [[ ${COMP_WORDS[1]} == "doctor" ]]; then
    COMPREPLY=( $(compgen -W "--json" -- "$cur") )
  elif [[ ${COMP_WORDS[1]} == "welcome" ]]; then
    COMPREPLY=( $(compgen -W "--json --profiles-root --profiles-dir --state-dir" -- "$cur") )
  elif [[ ${COMP_WORDS[1]} == "profile" && ${COMP_CWORD} -eq 2 ]]; then
    COMPREPLY=( $(compgen -W "list show check plan install installed" -- "$cur") )
  elif [[ ${COMP_WORDS[1]} == "profile" ]]; then
    case "${COMP_WORDS[2]}" in
      list)
        COMPREPLY=( $(compgen -W "--json --profiles-root --profiles-dir --state-dir --selection-file" -- "$cur") ) ;;
      show)
        COMPREPLY=( $(compgen -W "--json --profiles-root --profiles-dir --state-dir --selection-file" -- "$cur") ) ;;
      check|plan)
        COMPREPLY=( $(compgen -W "--json --profiles-root --profiles-dir --include-optional" -- "$cur") ) ;;
      install|apply)
        COMPREPLY=( $(compgen -W "--profiles-root --profiles-dir --state-dir --include-optional --accept-mixed --accept-proprietary" -- "$cur") ) ;;
      installed)
        COMPREPLY=( $(compgen -W "--json --profiles-root --profiles-dir --state-dir --selection-file" -- "$cur") ) ;;
    esac
  fi
}
complete -F _complete_zankouria zankouria
