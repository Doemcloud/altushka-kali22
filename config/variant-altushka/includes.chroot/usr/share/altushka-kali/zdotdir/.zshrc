# Оболочка проекта Altushka-kali. Сюда указывает ZDOTDIR, который задаёт `altushka engage shell`.
[[ -f ~/.zshrc ]] && source ~/.zshrc

# История команд хранится внутри зашифрованного проекта, а не в домашнем каталоге.
HISTFILE=$ALTUSHKA_WORKSPACE/zsh_history
RPROMPT="${RPROMPT:+$RPROMPT }%F{magenta}[$ALTUSHKA_ENGAGEMENT]%f"

zmodload zsh/datetime
autoload -Uz add-zsh-hook

_altushka_preexec() {
    _altushka_cmd=$1
    _altushka_started=$EPOCHSECONDS
}

# Запись в журнал делается после завершения команды, чтобы сохранить код выхода.
_altushka_precmd() {
    local code=$?
    [[ -n $_altushka_cmd ]] || return 0
    altushka journal add --exit $code --started $_altushka_started -- "$_altushka_cmd"
    _altushka_cmd=
}

add-zsh-hook preexec _altushka_preexec
add-zsh-hook precmd _altushka_precmd
